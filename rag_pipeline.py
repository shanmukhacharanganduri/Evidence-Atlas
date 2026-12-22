"""Grounded, citation-first retrieval for the Accreditation Evidence Assistant.

The ML stack (sentence-transformers) is imported lazily so the app shell and the unit tests do not pay for
it. Extracted text and embeddings are cached by content, so only new or changed text is processed.
"""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from rank_bm25 import BM25Okapi

import dense_index
import pdf_pages
from answering import RERANK_THRESHOLD, AnswerResult, candidate_statements, cut_penalty, select_answer, tokens
from corpus import Chunk, load_corpus

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder, SentenceTransformer

ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "docs"
CACHE_DIR = ROOT / "index_cache"
REGISTRY_PATH = ROOT / "document_registry.json"
MODEL_NAME = "all-MiniLM-L6-v2"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-2-v2"
RETRIEVAL_METHODS = ("Dense", "BM25", "BM25 + Reranker", "Hybrid + Reranker")
DEFAULT_METHOD = "Hybrid + Reranker"
ALL_INSTITUTIONS = "All institutions"
EMBED_BATCH = 64
ANSWER_CACHE_SIZE = 256

# (criterion, query, topic pattern, value pattern). A criterion counts as located only when one
# statement matches BOTH the topic and the value pattern, so a loosely related sentence cannot qualify.
ACCREDITATION_CRITERIA = [
    ("Student-Faculty Ratio", "What student-to-faculty ratio applies to academic departments?", r"student[- ]?(?:to[- ])?faculty|faculty ratio", r"\b\d+\s*:\s*\d+\b"),
    ("Attendance Policy", "What attendance threshold is mandatory for examinations?", r"attendance", r"\b\d{2,3}(?:\.\d+)?\s*%"),
    ("Minimum CGPA for Graduation", "What minimum CGPA is required for graduation?", r"\bcgpa\b|grade point average", r"\b\d+\.\d+\b"),
    ("Examination Malpractice Policy", "Which committee reviews examination malpractice?", r"malpractice", r"committee"),
    ("Medical Condonation", "What medical proof is needed for attendance condonation?", r"condon", r"medical"),
    ("Senate/BoG Minutes", "Who chaired the most recent Senate or BoG meeting?", r"\bchair(?:ed|man|person)?\b|presided", r"senate|board of (?:governors|management)|governing (?:body|council)|academic council"),
    ("IQAC Functioning", "What quality initiatives did IQAC recommend or implement?", r"\biqac\b|internal quality assurance", r"recommend|implement|initiative|resolved|decided"),
    ("Anti-Ragging Committee", "Who is on the anti-ragging committee and who chairs it?", r"anti[- ]ragging", r"committee|chair"),
    ("Grievance Redressal", "What is the grievance resolution timeline?", r"grievance", r"\b\d+[- ]days?\b|\b(?:seven|three|ten|fifteen|thirty) (?:working )?days"),
    ("Research Seed Grants", "What research seed grants were approved for faculty research?", r"seed (?:grant|fund)", r"₹|\brs\.?\s*\d|\blakh|\bcrore"),
    ("Research Promotion Policy", "What incentives exist for faculty publishing in top-tier journals?", r"research promotion|incentive", r"journal|publication"),
    ("Ph.D / Doctoral Programme", "Does the institution have a doctoral or Ph.D programme?", r"\bph\.?\s?d\b|doctoral", r"programme|program|admitted|enrol|awarded"),
    ("Campus Safety Protocol", "What is the campus safety protocol or duty officer contact?", r"campus safety|duty officer|helpline", r"\+?\d[\d\s\-]{6,}|contact"),
    ("Library Resources", "What is the library collection size or budget?", r"library", r"\d[\d,]*\s*(?:books|volumes|titles|journals|e-?resources)|budget|₹"),
    ("Scholarship & Financial Aid", "What scholarships or financial aid schemes are available to students?", r"scholarship|financial aid|fee waiver", r"\d|₹|%|eligib"),
    ("Placement & Industry Connect", "What is the campus placement record or industry tie-up policy?", r"placement", r"\d+"),
]


@dataclass(frozen=True)
class RetrievalResult:
    chunk: Chunk
    score: float


def _all_zero(statement: str) -> bool:
    """True when a statement's numeric values are all zero (e.g. an enrolment form with 0 students)."""
    numbers = re.findall(r"\d[\d,]*(?:\.\d+)?", statement)
    return bool(numbers) and all(float(n.replace(",", "")) == 0 for n in numbers)


class ModelRegistry:
    """Process-wide holder of the two models: each is loaded once and survives corpus rebuilds.

    Tokenizers are not safe to share between threads, so inference is serialised as well as loading.
    A load failure is remembered (and disclosed to users) until `reset_errors` allows another attempt.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._models: dict[str, Any] = {}
        self.errors: dict[str, str] = {}

    def _run(self, name: str, loader: Callable[[str], Any], use: Callable[[Any], Any]) -> Any | None:
        with self._lock:
            if name in self.errors:
                return None
            try:
                if name not in self._models:
                    self._models[name] = loader(name)
                return use(self._models[name])
            except Exception as error:
                self.errors[name] = f"{type(error).__name__}: {error}"[:200]
                return None

    def embed(self, texts: Sequence[str]) -> np.ndarray | None:
        return self._run(MODEL_NAME, _load_embedder, lambda model: model.encode(
            list(texts), batch_size=EMBED_BATCH, normalize_embeddings=True, show_progress_bar=False))

    def relevance(self, query: str, texts: Sequence[str]) -> list[float] | None:
        if not texts:
            return None
        scores = self._run(RERANKER_MODEL, _load_cross_encoder, lambda model: model.predict(
            [(query, text) for text in texts], show_progress_bar=False))
        return None if scores is None else [float(score) for score in scores]

    def reset_errors(self) -> None:
        with self._lock:
            self.errors.clear()


MODELS = ModelRegistry()


class AccreditationRAG:
    def __init__(self, docs_dir: Path = DOCS_DIR, cache_dir: Path = CACHE_DIR,
                 registry_path: Path | None = REGISTRY_PATH, models: ModelRegistry | None = None) -> None:
        self.docs_dir, self.cache_dir = Path(docs_dir), Path(cache_dir)
        self.models = models or MODELS
        self.chunks, self.documents, self.fingerprint = load_corpus(self.docs_dir, self.cache_dir, registry_path)
        self.index_version = self.fingerprint[:12]
        self.bm25 = BM25Okapi([tokens(chunk.text) or [""] for chunk in self.chunks]) if self.chunks else None
        self._default_idf = max(self.bm25.idf.values(), default=1.0) if self.bm25 else 1.0
        members: dict[str, list[int]] = {}
        for index, chunk in enumerate(self.chunks):
            members.setdefault(chunk.institution, []).append(index)
        self._members = {name: np.array(indices) for name, indices in members.items()}
        self._matrix: np.ndarray | None = None
        self._lock = threading.Lock()
        self._answers: OrderedDict[tuple, AnswerResult] = OrderedDict()

    # ------------------------------------------------------------------ status

    @property
    def institutions(self) -> list[str]:
        """Every institution with a registered document, including those whose files are all scans."""
        return sorted({document.institution for document in self.documents})

    def notices(self) -> list[str]:
        notes = []
        if error := self.models.errors.get(MODEL_NAME):
            notes.append(f"Semantic (dense) search is unavailable, so lexical search was used: {error}")
        if error := self.models.errors.get(RERANKER_MODEL):
            notes.append(f"The reranking model is unavailable, so passages are ordered by first-stage score: {error}")
        return notes

    # ------------------------------------------------------------------ dense index

    def _dense_matrix(self) -> np.ndarray | None:
        if self._matrix is not None or not self.chunks:
            return self._matrix
        with self._lock:
            if self._matrix is None:
                def encode(texts: list[str]) -> np.ndarray:
                    vectors = self.models.embed(texts)
                    if vectors is None:
                        raise RuntimeError("the embedding model is unavailable")
                    return vectors
                try:
                    self._matrix = dense_index.build_matrix(
                        [chunk.text for chunk in self.chunks], encode, self.cache_dir / "embeddings.npz", MODEL_NAME)
                except RuntimeError as error:
                    self.models.errors.setdefault(MODEL_NAME, str(error))
        return self._matrix

    def prepare(self) -> None:
        """Embed new passages and load both models, so the first question does not wait for them."""
        if self.chunks:
            self._dense_matrix()
            self.models.embed(["warm up"])
            self.models.relevance("warm up", ["warm up"])

    # ------------------------------------------------------------------ retrieval

    def _allowed(self, institution: str | None) -> np.ndarray | None:
        return None if institution is None else self._members.get(institution, np.array([], dtype=int))

    def dense_search(self, query: str, top_k: int = 5, institution: str | None = None) -> list[RetrievalResult]:
        matrix = self._dense_matrix()
        vector = None if matrix is None else self.models.embed([query])
        if matrix is None or vector is None:
            return []  # disclosed through notices(); callers fall back to lexical results
        scores = matrix @ np.asarray(vector[0], dtype=np.float32)
        return [RetrievalResult(self.chunks[i], max(0.0, float(scores[i])))
                for i in dense_index.top_matches(scores, top_k, self._allowed(institution))]

    def lexical_search(self, query: str, top_k: int = 5, institution: str | None = None) -> list[RetrievalResult]:
        """Pure BM25: no semantic model involved."""
        if self.bm25 is None:
            return []
        scores = np.asarray(self.bm25.get_scores(tokens(query)), dtype=float)
        return [RetrievalResult(self.chunks[i], float(scores[i]))
                for i in dense_index.top_matches(scores, top_k, self._allowed(institution)) if scores[i] > 0]

    def _rerank(self, query: str, candidates: list[RetrievalResult], top_k: int) -> list[RetrievalResult]:
        items = _unique(candidates)
        if not items:
            return []
        scores = self.models.relevance(query, [item.chunk.text for item in items])
        if scores is None:  # disclosed through notices(); keep first-stage order
            return items[:top_k]
        ranked = sorted(zip(items, scores), key=lambda pair: pair[1], reverse=True)
        return [RetrievalResult(item.chunk, float(score)) for item, score in ranked[:top_k]]

    def bm25_rerank_search(self, query: str, top_k: int = 5, institution: str | None = None) -> list[RetrievalResult]:
        candidates = self.lexical_search(query, max(20, top_k * 4), institution)
        if not candidates:  # a paraphrase may share no vocabulary with the record
            candidates = self.dense_search(query, max(20, top_k * 4), institution)
        return self._rerank(query, candidates, top_k)

    def _hybrid_candidates(self, query: str, pool: int, institution: str | None) -> list[RetrievalResult]:
        return _unique(self.dense_search(query, pool, institution) + self.lexical_search(query, pool, institution))

    def hybrid_search(self, query: str, top_k: int = 5, institution: str | None = None) -> list[RetrievalResult]:
        return self._rerank(query, self._hybrid_candidates(query, max(20, top_k * 4), institution), top_k)

    def search(self, query: str, method: str, top_k: int = 5, institution: str | None = None) -> list[RetrievalResult]:
        institution = _scope_filter(institution)
        if method == "Dense":
            results = self.dense_search(query, top_k, institution)
            return results or self.lexical_search(query, top_k, institution)
        if method == "BM25":
            return self.lexical_search(query, top_k, institution)
        if method == "BM25 + Reranker":
            return self.bm25_rerank_search(query, top_k, institution)
        if method == "Hybrid + Reranker":
            return self.hybrid_search(query, top_k, institution)
        raise ValueError(f"Unknown retrieval method: {method}")

    # ------------------------------------------------------------------ answers

    def _idf(self, term: str) -> float:
        """Inverse document frequency of a query term in this corpus (rare terms weigh more)."""
        if self.bm25 is None:
            return 1.0
        return max(0.1, float(self.bm25.idf.get(term, self._default_idf)))

    def _is_known(self, word: str) -> bool:
        return self.bm25 is None or all(part in self.bm25.idf for part in tokens(word))

    def answer_from_results(self, query: str, results: list[RetrievalResult], method: str = "",
                            institution: str | None = None) -> AnswerResult:
        started = time.perf_counter()
        base: dict[str, Any] = dict(query=query, institution=institution, method=method, index_version=self.index_version)
        selection, reason = select_answer(query, results, scorer=self.models.relevance, term_weight=self._idf,
                                          is_known=self._is_known)
        notices = self.notices()
        seconds = time.perf_counter() - started
        if selection is None:
            return AnswerResult(status="insufficient_evidence", candidates=list(results), notices=notices,
                                reason=reason, seconds=seconds, **base)
        scope_institutions = sorted({r.chunk.institution for r in results})
        if institution is None and len(scope_institutions) > 1:
            notices.append("The retrieved passages come from several institutions (" + ", ".join(scope_institutions)
                           + "). Choose an institution to scope the answer.")
        return AnswerResult(status="answered", statement=selection.statement, citation=selection.chunk,
                            support_rank=selection.rank, score=selection.score, candidates=list(results),
                            notices=notices, seconds=seconds, **base)

    def answer(self, query: str, method: str = DEFAULT_METHOD, institution: str | None = None) -> AnswerResult:
        started = time.perf_counter()
        institution = _scope_filter(institution)
        key = (" ".join(query.split()), method, institution)
        with self._lock:
            cached = self._answers.get(key)
            if cached is not None:
                self._answers.move_to_end(key)
        if cached is not None:
            return replace(cached, seconds=time.perf_counter() - started)
        try:
            results = self.search(query, method, top_k=5, institution=institution)
            result = self.answer_from_results(query, results, method, institution)
        except Exception as error:  # typed error state, distinct from "no evidence"
            return AnswerResult(query=query, status="processing_error", error=f"{type(error).__name__}: {error}",
                                method=method, institution=institution, index_version=self.index_version,
                                notices=self.notices())
        result.seconds = time.perf_counter() - started
        if not self.models.errors:  # never keep an answer produced in degraded mode
            with self._lock:
                self._answers[key] = result
                while len(self._answers) > ANSWER_CACHE_SIZE:
                    self._answers.popitem(last=False)
        return result

    # ------------------------------------------------------------------ coverage

    def criterion_coverage(self, institution: str | None = None) -> list[dict]:
        """Locate a statement for each criterion whose text matches BOTH its topic and value patterns.

        "Located" means the best matching statement is relevant to the criterion question; "Partial"
        means a statement matches the patterns but is weakly relevant. Neither is a compliance
        finding and every row starts as "Not reviewed".
        """
        institution = _scope_filter(institution)
        scope_docs = [d for d in self.documents if institution is None or d.institution == institution]
        gaps = [d for d in scope_docs if d.status in ("no_text", "error")]
        rows = []
        for criterion, query, topic, value in ACCREDITATION_CRITERIA:
            topic_re, value_re = re.compile(topic, re.I), re.compile(value, re.I)
            # Only passages with a statement matching the patterns can count, so score those statements directly
            # instead of first reranking every retrieved passage.
            results = self._hybrid_candidates(query, 40, institution)
            matches: list[tuple[str, Chunk]] = []
            for result in results:
                for statement in candidate_statements(result.chunk.text):
                    if topic_re.search(statement) and value_re.search(statement) and not _all_zero(statement):
                        matches.append((statement, result.chunk))
            best, score = None, None
            if matches:
                scores = self.models.relevance(query, [m[0] for m in matches])
                if scores is None:  # no reranker: cannot judge relevance, so never report "Located"
                    best, score = matches[0], None
                else:
                    ranking = [value - cut_penalty(match[0]) for value, match in zip(scores, matches)]
                    index = ranking.index(max(ranking))
                    best, score = matches[index], float(scores[index])
            row = {"Criterion": criterion, "Review": "Not reviewed", "Institution": "", "synthetic": False}
            if best is None:
                note = "No statement matching this criterion was located in the searchable records."
                if gaps:
                    note += f" {len(gaps)} document(s) in this scope have no searchable text and were not searched."
                row.update({"Evidence strength": "No evidence located", "Coverage score": 0, "Color": "none",
                            "Finding": note, "Citation": "—", "source": "", "page": ""})
            else:
                statement, chunk = best
                located = score is not None and score >= RERANK_THRESHOLD
                row.update({
                    "Evidence strength": "Located" if located else "Partial match",
                    "Coverage score": 3 if located else 2, "Color": "strong" if located else "thin",
                    "Finding": statement, "Citation": f"[Source: {chunk.source}, Page: {chunk.page}]",
                    "source": chunk.source, "page": str(chunk.page),
                    "Institution": chunk.institution, "synthetic": chunk.synthetic,
                })
            rows.append(row)
        return rows

    # ------------------------------------------------------------------ review alerts

    def governance_gaps(self, institution: str | None = None) -> list[dict[str, str]]:
        """Flag differing values for the same norm WITHIN one institution, for human review."""
        patterns = [
            ("Attendance threshold", r"attendance", r"\b\d{2,3}(?:\.\d+)?\s?%"),
            ("Student-faculty ratio", r"student[- ]to[- ]faculty|faculty ratio", r"\b\d+\s*:\s*\d+\b"),
            ("Grievance timeline", r"grievance|resolution timeline", r"\b\d+[- ]days?\b"),
        ]
        institution = _scope_filter(institution)
        by_institution: dict[str, list[Chunk]] = {}
        for chunk in self.chunks:
            if institution is None or chunk.institution == institution:
                by_institution.setdefault(chunk.institution, []).append(chunk)
        alerts: list[dict[str, str]] = []
        for owner, chunks in sorted(by_institution.items()):
            for label, topic, value in patterns:
                seen: dict[str, tuple[str, int]] = {}
                for chunk in chunks:
                    if re.search(topic, chunk.text, re.I):
                        for found in re.findall(value, chunk.text, re.I):
                            seen.setdefault(found.replace(" ", "").lower(), (chunk.source, chunk.page))
                if len(seen) > 1:
                    cited = "; ".join(f"{v} [Source: {s}, Page: {p}]" for v, (s, p) in seen.items())
                    alerts.append({"level": "Potential variation", "institution": owner,
                                   "message": f"{label} appears with several values within {owner}: {cited}. "
                                              "These may be different cases (e.g. bands) or a real conflict; check authority and effective date."})
            for chunk in chunks:
                if re.search(r"\bresolution\s*:|\bapproved\b", chunk.text, re.I) and re.search(r"ratio|attendance|grant", chunk.text, re.I):
                    alerts.append({"level": "Resolution review", "institution": owner,
                                   "message": f"A potentially controlling resolution was found; compare it with older regulations before relying on it. [Source: {chunk.source}, Page: {chunk.page}]"})
                    break
        return alerts

    # ------------------------------------------------------------------ source pages

    def source_path(self, source: str) -> Path:
        """Resolve a registered source name, refusing anything outside the corpus folder."""
        root = self.docs_dir.resolve()
        path = (root / source).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() != ".pdf" or not path.is_file():
            raise FileNotFoundError(source)
        return path

    def page_count(self, source: str) -> int:
        return pdf_pages.page_count(self.source_path(source))

    def page_text(self, source: str, page: int) -> str:
        return pdf_pages.page_text(self.source_path(source), page)

    def render_page(self, source: str, page: int, statement: str = "", terms: Sequence[str] = ()) -> pdf_pages.RenderedPage:
        return pdf_pages.render(self.source_path(source), page, statement, terms)


def _unique(results: Sequence[RetrievalResult]) -> list[RetrievalResult]:
    """First occurrence of each passage, in order."""
    seen: dict[str, RetrievalResult] = {}
    for item in results:
        seen.setdefault(item.chunk.id, item)
    return list(seen.values())


def _scope_filter(institution: str | None) -> str | None:
    return None if institution in (None, "", ALL_INSTITUTIONS) else institution


def _load_local_first(factory: Callable[..., Any], name: str) -> Any:
    try:
        return factory(name, local_files_only=True)
    except Exception:  # not cached yet: download once
        return factory(name, local_files_only=False)


def _load_embedder(name: str) -> SentenceTransformer:
    from sentence_transformers import SentenceTransformer
    return _load_local_first(SentenceTransformer, name)


def _load_cross_encoder(name: str) -> CrossEncoder:
    from sentence_transformers import CrossEncoder
    return _load_local_first(CrossEncoder, name)


def build_rag() -> AccreditationRAG:
    return AccreditationRAG()
