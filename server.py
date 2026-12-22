"""Evidence Atlas: HTTP API and web UI.

A thin FastAPI layer over the retrieval backend. Retrieval runs only when a question is submitted; coverage and
evaluation run only on request. The browser UI lives in static/.

Run:  python server.py   (or: uvicorn server:app)
"""
from __future__ import annotations

import threading
from collections.abc import Callable, Iterable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

try:
    from fastapi import FastAPI, HTTPException, Query, Request
    from fastapi.concurrency import run_in_threadpool
    from fastapi.responses import FileResponse, JSONResponse, Response
    from fastapi.staticfiles import StaticFiles
    from pydantic import BaseModel, Field
    from starlette.middleware.gzip import GZipMiddleware

    import rag_pipeline
    from answering import tokens
    from backend import Backend, EvaluationRunning
    from corpus import corpus_stamp
    from rag_pipeline import ACCREDITATION_CRITERIA, ALL_INSTITUTIONS, DEFAULT_METHOD
    from reviews import DECISIONS, ReviewStore
    from uploads import MAX_UPLOAD_BYTES, UPLOAD_INSTITUTIONS, UploadError, save_pdf
except ModuleNotFoundError as missing:
    import sys
    raise SystemExit(
        f"Missing dependency '{missing.name}' for {sys.executable}.\n"
        "Run the app with the project environment:  .venv\\Scripts\\python.exe server.py\n"
        "(or activate it first with .venv\\Scripts\\activate, or run: pip install -r requirements.txt)"
    ) from None

STATIC_DIR = Path(__file__).resolve().parent / "static"
REVIEWS_PATH = rag_pipeline.ROOT / "data" / "reviews.sqlite3"
STATUS_LABELS = {"ok": "Searchable", "partial": "Partly searchable", "no_text": "No searchable text", "error": "Unreadable"}
UNSEARCHABLE = ("no_text", "error")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
MAX_QUESTION = 500
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
CONTENT_SECURITY_POLICY = "; ".join((
    "default-src 'self'", "img-src 'self' data: blob:", "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src https://fonts.gstatic.com", "object-src 'none'", "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'",
))


class RevalidatedStatic(StaticFiles):
    """Static assets revalidate on every load (cheap ETag check), so a UI update is never masked by a stale cache."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


class ScopeRequest(BaseModel):
    scope: str = Field(ALL_INSTITUTIONS, max_length=200)


class AskRequest(ScopeRequest):
    question: str = Field(max_length=MAX_QUESTION)


class ReviewRequest(ScopeRequest):
    criterion: str = Field(max_length=200)
    decision: str = Field(max_length=40)
    note: str = Field("", max_length=1000)
    reviewer: str = Field("", max_length=100)


def _chunk(chunk) -> dict:
    return {"id": chunk.id, "text": chunk.text, "source": chunk.source, "page": chunk.page,
            "institution": chunk.institution, "synthetic": chunk.synthetic}


def _answer(result) -> dict:
    cited = result.citation.id if result.citation else None
    return {
        "query": result.query, "status": result.status, "statement": result.statement,
        "citation": _chunk(result.citation) if result.citation else None,
        "candidates": [{**_chunk(item.chunk), "score": round(float(item.score), 4), "used": item.chunk.id == cited}
                       for item in result.candidates],
        "notices": list(result.notices), "reason": result.reason, "error": result.error,
        "institution": result.institution, "seconds": round(result.seconds, 3),
        "terms": sorted({t for t in tokens(result.query) if len(t) > 3}, key=len, reverse=True),
    }


def _document(d) -> dict:
    return {"source": d.source, "institution": d.institution, "status": d.status,
            "status_label": STATUS_LABELS.get(d.status, d.status), "pages": d.pages,
            "pages_without_text": len(d.zero_text_pages), "passages": d.chunks, "synthetic": d.synthetic}


def _evaluation(frame) -> dict:
    from evaluate import METHODS, summarise
    summary = summarise(frame)
    fields = ("recall_at_5", "mrr", "answer_correct", "correct_abstentions")
    columns = ["#", "Accreditation query", "Label", "Expected evidence", "Reported Outcome", "Reported Answer"]
    return {
        "run_id": frame.attrs.get("run_id", ""),
        "summary": [{"method": label, "negative_cases": summary["negative_cases"], **{f: summary[name][f] for f in fields}}
                    for name, label in METHODS.items()],
        "rows": frame[columns].to_dict(orient="records"),
    }


def _hostname(netloc: str) -> str:
    try:
        return (urlsplit(f"//{netloc}").hostname or "").lower()
    except ValueError:
        return ""


def _attachment(name: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{name}"'}


def create_app(factory: Callable[[], Any] | None = None, warm: bool = True, reviews_path: Path = REVIEWS_PATH,
               docs_dir: Path = rag_pipeline.DOCS_DIR, allowed_hosts: Iterable[str] = LOCAL_HOSTS) -> FastAPI:
    backend = Backend(factory or rag_pipeline.build_rag, lambda: corpus_stamp(docs_dir, rag_pipeline.REGISTRY_PATH))
    reviews = ReviewStore(reviews_path)
    hosts = {host.lower() for host in allowed_hosts}

    @asynccontextmanager
    async def lifespan(_api: FastAPI):
        if warm:  # in the background, so the UI can show progress instead of hanging
            threading.Thread(target=backend.warm, daemon=True).start()
        yield

    api = FastAPI(title="Evidence Atlas", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan)
    api.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)

    @api.middleware("http")
    async def protect(request: Request, call_next):
        """There is no login, so only answer to known host names and refuse writes started by other websites."""
        host = request.headers.get("host", "")
        if _hostname(host) not in hosts:
            response: Response = JSONResponse({"detail": "Unknown host name. Start the server with --allow-host to permit it."}, 400)
        elif request.method not in ("GET", "HEAD", "OPTIONS") and (
                (origin := request.headers.get("origin")) is not None and urlsplit(origin).netloc.lower() != host.lower()):
            response = JSONResponse({"detail": "Requests from other websites are not allowed."}, 403)
        else:
            response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if not request.url.path.startswith("/api/docs"):  # the API reference loads its viewer from a CDN
            response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        return response

    def rag() -> Any:
        try:
            return backend.get()
        except Exception as error:
            raise HTTPException(503, f"The evidence index could not be loaded: {error}") from error

    def check_scope(current: Any, scope: str) -> str:
        """An unknown institution must be an error, not an apparent absence of evidence."""
        scope = scope or ALL_INSTITUTIONS
        if scope != ALL_INSTITUTIONS and scope not in current.institutions:
            raise HTTPException(422, f'"{scope}" is not an institution in this corpus. Choose another scope.')
        return scope

    # ------------------------------------------------------------------ status

    def ready_status(current: Any) -> dict:
        documents = current.documents
        return {
            "state": "ready", "error": "",
            "documents": len(documents),
            "searchable": sum(1 for d in documents if d.status not in UNSEARCHABLE),
            "partial": sum(1 for d in documents if d.status == "partial"),
            "passages": len(current.chunks),
            "index_version": current.index_version or "",
            "institutions": [ALL_INSTITUTIONS, *current.institutions],
            "all_institutions": ALL_INSTITUTIONS,
            "criteria": len(ACCREDITATION_CRITERIA),
            "decisions": list(DECISIONS),
            "upload_institutions": UPLOAD_INSTITUTIONS,
            "max_upload_bytes": MAX_UPLOAD_BYTES,
        }

    @api.get("/api/status")
    def status(wait: bool = False):
        current = rag() if wait else backend.peek()
        if current is None:
            return {"state": "error" if backend.error else "loading", "error": backend.error}
        return ready_status(current)

    # ------------------------------------------------------------------ ask

    @api.post("/api/ask")
    def ask(request: AskRequest):
        question = request.question.strip()
        if not question:
            raise HTTPException(422, "Enter a question to search the records.")
        current = rag()
        if not current.chunks:
            raise HTTPException(409, "No searchable PDF text was found. Add text-based PDFs and rescan the corpus.")
        return _answer(current.answer(question, DEFAULT_METHOD, check_scope(current, request.scope)))

    # ------------------------------------------------------------------ coverage and reviews

    def coverage_payload(current: Any, scope: str, result: tuple[list[dict], list[dict]]) -> dict:
        rows, alerts = result
        gaps = [d.source for d in current.documents
                if scope in (ALL_INSTITUTIONS, d.institution) and d.status in UNSEARCHABLE]
        visible = [{k: v for k, v in row.items() if k != "Color"} for row in reviews.apply(scope, rows)]
        return {"scope": scope, "rows": visible, "gaps": gaps, "alerts": alerts, "index_version": current.index_version}

    @api.post("/api/coverage")
    def coverage(request: ScopeRequest):
        current = rag()
        scope = check_scope(current, request.scope)
        return coverage_payload(current, scope, backend.coverage(current, scope))

    @api.get("/api/coverage")
    def cached_coverage(scope: str = ALL_INSTITUTIONS):
        current = rag()
        scope = check_scope(current, scope)
        result = backend.cached_coverage(current, scope)
        return coverage_payload(current, scope, result) if result else {"scope": scope, "rows": None}

    @api.put("/api/reviews")
    def review(request: ReviewRequest):
        current = rag()
        scope = check_scope(current, request.scope)
        rows = backend.coverage(current, scope)[0]
        row = next((r for r in rows if r["Criterion"] == request.criterion), None)
        if row is None:
            raise HTTPException(404, "This criterion is not part of the coverage review.")
        try:
            reviews.save(scope, row, request.decision, request.note, request.reviewer)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return {k: v for k, v in reviews.apply(scope, [row])[0].items() if k != "Color"}

    @api.get("/api/coverage/export.{fmt}")
    def export(fmt: Literal["docx", "pdf", "csv"], scope: str = ALL_INSTITUTIONS):
        import exports
        current = rag()
        scope = check_scope(current, scope)
        rows = reviews.apply(scope, backend.coverage(current, scope)[0])
        write, media_type = {"docx": (exports.export_docx, DOCX_TYPE), "pdf": (exports.export_pdf, "application/pdf"),
                             "csv": (exports.export_csv, "text/csv")}[fmt]
        return Response(write(rows, scope), media_type=media_type, headers=_attachment(f"evidence_pack.{fmt}"))

    # ------------------------------------------------------------------ corpus

    @api.get("/api/documents")
    def documents():
        return [_document(d) for d in rag().documents]

    def rebuilt_status() -> dict:
        try:
            return ready_status(backend.rebuild())
        except Exception as error:
            raise HTTPException(503, f"The corpus could not be rescanned: {error}") from error

    @api.post("/api/rescan")
    def rescan():
        return rebuilt_status()

    @api.post("/api/documents", status_code=201)
    async def upload(request: Request, filename: Annotated[str, Query(max_length=300)],
                     institution: Annotated[str, Query(max_length=200)] = UPLOAD_INSTITUTIONS[0]):
        """Add one PDF, sent as the raw request body, and index it."""
        data = bytearray()
        async for part in request.stream():
            data += part
            if len(data) > MAX_UPLOAD_BYTES:
                raise HTTPException(413, f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
        try:
            source = await run_in_threadpool(save_pdf, docs_dir, filename, institution, bytes(data))
        except UploadError as error:
            raise HTTPException(422, str(error)) from error
        except FileExistsError as error:
            raise HTTPException(409, str(error)) from error
        current = await run_in_threadpool(rebuilt_status)
        record = next((d for d in rag().documents if d.source == source), None)
        return {"status": current, "document": _document(record) if record else None}

    # ------------------------------------------------------------------ source pages

    def read_source(call: Callable[[], Any]) -> Any:
        try:
            return call()
        except HTTPException:
            raise
        except FileNotFoundError as error:
            raise HTTPException(404, "This source file is no longer in the corpus folder. Rescan the corpus.") from error
        except IndexError as error:
            raise HTTPException(404, "That page does not exist in this document.") from error
        except (RuntimeError, ValueError) as error:  # MuPDF errors for damaged files
            raise HTTPException(422, "This document could not be read. The file may be damaged.") from error

    @api.get("/api/source/info")
    def source_info(source: str):
        return {"source": source, "pages": read_source(lambda: rag().page_count(source))}

    @api.get("/api/source/page")
    def source_page(source: str, page: Annotated[int, Query(ge=1)] = 1, terms: Annotated[str, Query(max_length=1000)] = "",
                    statement: Annotated[str, Query(max_length=2000)] = ""):
        current = rag()
        words = tuple(sorted({t for t in terms.split(",") if t}))[:12]
        rendered = read_source(lambda: backend.page(current, source, page, statement.strip(), words))
        return Response(rendered.data, media_type=rendered.media_type,
                        headers={"Cache-Control": "private, max-age=3600", "X-Highlight": rendered.highlight,
                                 "X-Highlight-Position": str(rendered.position)})

    @api.get("/api/source/text")
    def source_text(source: str, page: Annotated[int, Query(ge=1)] = 1):
        return {"text": read_source(lambda: rag().page_text(source, page))}

    @api.get("/api/source/pdf")
    def source_pdf(source: str):
        path = read_source(lambda: rag().source_path(source))
        return FileResponse(path, media_type="application/pdf", filename=path.name, content_disposition_type="inline")

    # ------------------------------------------------------------------ evaluation

    @api.get("/api/evaluation")
    def evaluation_info():
        """What the benchmark contains, plus the latest run for the current index, if any."""
        from evaluate import BENCHMARK, DEFAULT_SCOPE
        positives = sum(1 for case in BENCHMARK if case[3] == "Evidence expected")
        return {"positives": positives, "controls": len(BENCHMARK) - positives,
                "scope": DEFAULT_SCOPE if DEFAULT_SCOPE in rag().institutions else None,
                "run": None if backend.evaluation is None else _evaluation(backend.evaluation)}

    @api.post("/api/evaluation")
    def evaluation():
        from evaluate import DEFAULT_SCOPE, run_evaluation
        current = rag()
        scope = DEFAULT_SCOPE if DEFAULT_SCOPE in current.institutions else None
        try:
            return _evaluation(backend.evaluate(lambda: run_evaluation(current, scope)))
        except EvaluationRunning as error:
            raise HTTPException(409, "An evaluation is already running. Wait for it to finish.") from error

    @api.get("/api/evaluation.csv")
    def evaluation_csv():
        frame = backend.evaluation
        if frame is None:
            raise HTTPException(409, "Run the evaluation first.")
        return Response(frame.to_csv(index=False), media_type="text/csv",
                        headers=_attachment(f"evaluation_{frame.attrs.get('run_id', 'run')}.csv"))

    # ------------------------------------------------------------------ UI

    @api.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    api.mount("/static", RevalidatedStatic(directory=STATIC_DIR), name="static")
    return api


app = create_app()


def main() -> None:
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(description="Run the Evidence Atlas web app.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--allow-host", action="append", default=[], metavar="NAME",
                        help="extra host name users may open the app under (repeatable); needed when --host is not local")
    args = parser.parse_args()
    print(f"Evidence Atlas: http://{args.host}:{args.port}")
    uvicorn.run(create_app(allowed_hosts=[*LOCAL_HOSTS, args.host, *args.allow_host]), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
