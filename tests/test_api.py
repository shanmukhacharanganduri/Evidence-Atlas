"""HTTP API over a real pipeline with fake models and a small generated corpus."""
import csv
import io

import pytest
from fastapi.testclient import TestClient
from helpers import make_pdf

import server

ALL = "All institutions"
KMIT = "kmec_archive/kmit/attendance.pdf"


@pytest.fixture
def client(build, docs, tmp_path):
    app = server.create_app(build, warm=False, reviews_path=tmp_path / "reviews.sqlite3", docs_dir=docs)
    with TestClient(app, base_url="http://localhost") as test:
        yield test


@pytest.fixture
def pdf(tmp_path):
    return make_pdf(tmp_path / "new.pdf", [["The hostel closes at ten in the evening every day."]]).read_bytes()


def ask(client, question="What minimum attendance is mandatory?", scope="KMIT"):
    return client.post("/api/ask", json={"question": question, "scope": scope})


def review(client, **changes):
    return client.put("/api/reviews", json={"scope": "KMIT", "criterion": "Attendance Policy", "decision": "Verified", **changes})


def test_status_reports_loading_then_the_corpus(client):
    assert client.get("/api/status").json()["state"] == "loading"
    status = client.get("/api/status", params={"wait": True}).json()
    assert (status["state"], status["documents"], status["searchable"]) == ("ready", 9, 8)
    assert status["institutions"] == [ALL, "CBIT", "KMIT", "NGIT", "Unspecified"]


def test_answer_marks_the_supporting_passage(client):
    body = ask(client).json()
    assert body["status"] == "answered" and "75%" in body["statement"]
    assert body["citation"]["source"] == KMIT and body["citation"]["page"] == 1
    assert [c["source"] for c in body["candidates"] if c["used"]] == [KMIT]


def test_unanswerable_question_abstains(client):
    body = ask(client, "Which department owns the Novalux asteroid laboratory?").json()
    assert body["status"] == "insufficient_evidence" and body["citation"] is None and "novalux" in body["reason"]


@pytest.mark.parametrize(("question", "scope"), [("   ", ALL), ("x" * 501, ALL), ("Is attendance mandatory?", "Atlantis")])
def test_invalid_questions_are_rejected(client, question, scope):
    assert ask(client, question, scope).status_code == 422


@pytest.mark.parametrize("path", ["/api/coverage", "/api/coverage/export.csv"])
def test_unknown_scope_is_an_error_everywhere(client, path):
    assert client.get(path, params={"scope": "Atlantis"}).status_code == 422


def test_coverage_runs_on_demand_and_reports_gaps(client):
    assert client.get("/api/coverage", params={"scope": ALL}).json()["rows"] is None
    body = client.post("/api/coverage", json={"scope": ALL}).json()
    assert len(body["rows"]) == 16 and body["gaps"] == ["scan.pdf"] and "Color" not in body["rows"][0]
    assert client.get("/api/coverage", params={"scope": ALL}).json()["rows"] == body["rows"]


def test_review_is_saved_shown_and_exported(client):
    row = review(client, note="Read in full", reviewer="Asha").json()
    assert (row["Review"], row["reviewer"], row["review_stale"]) == ("Verified", "Asha", False)
    rows = client.get("/api/coverage", params={"scope": "KMIT"}).json()["rows"]
    assert next(r for r in rows if r["Criterion"] == "Attendance Policy")["review_note"] == "Read in full"
    export = client.get("/api/coverage/export.csv", params={"scope": "KMIT"})
    exported = {r["Criterion"]: r for r in csv.DictReader(io.StringIO(export.content.decode("utf-8-sig")))}
    assert exported["Attendance Policy"]["Review"] == "Verified" and exported["Attendance Policy"]["Reviewer"] == "Asha"


def test_review_goes_stale_when_the_document_changes(client, docs):
    review(client)
    make_pdf(docs / KMIT, [["A minimum attendance of 80% is mandatory for every examination at KMIT."]])
    rows = client.post("/api/coverage", json={"scope": "KMIT"}).json()["rows"]
    row = next(r for r in rows if r["Criterion"] == "Attendance Policy")
    assert "80%" in row["Finding"] and row["review_stale"]


def test_invalid_reviews_are_rejected(client):
    assert review(client, criterion="Nonsense").status_code == 404
    assert review(client, decision="Approved").status_code == 422
    assert review(client, criterion="Library Resources").status_code == 422  # nothing located to verify
    assert review(client, note="x" * 1001).status_code == 422


@pytest.mark.parametrize(("fmt", "magic"), [("docx", b"PK"), ("pdf", b"%PDF"), ("csv", b"\xef\xbb\xbf")])
def test_exports_download(client, fmt, magic):
    response = client.get(f"/api/coverage/export.{fmt}", params={"scope": "KMIT"})
    assert response.status_code == 200 and response.content.startswith(magic)
    assert f'filename="evidence_pack.{fmt}"' in response.headers["content-disposition"]


def test_unknown_export_format_is_rejected(client):
    assert client.get("/api/coverage/export.exe").status_code == 422


def test_uploaded_document_becomes_searchable(client, pdf):
    response = client.post("/api/documents", params={"filename": "Hostel.pdf", "institution": "KMIT"}, content=pdf)
    body = response.json()
    assert response.status_code == 201 and body["document"]["source"] == "kmec_archive/kmit/Hostel.pdf"
    assert body["status"]["documents"] == 10
    assert "ten in the evening" in ask(client, "When does the hostel close in the evening?").json()["statement"]


def test_refused_uploads(client, pdf, monkeypatch):
    def send(content=pdf, **params):
        return client.post("/api/documents", params={"filename": "a.pdf", "institution": "KMIT", **params}, content=content).status_code
    assert send() == 201 and send() == 409
    assert send(b"not a pdf", filename="b.pdf") == 422
    assert send(filename="b.pdf", institution="Atlantis") == 422
    monkeypatch.setattr(server, "MAX_UPLOAD_BYTES", 10)
    assert send(filename="c.pdf") == 413


def test_source_pages(client):
    assert client.get("/api/source/info", params={"source": KMIT}).json()["pages"] == 2
    page = client.get("/api/source/page", params={"source": KMIT, "page": 1, "statement": "A minimum attendance of 75% is mandatory"})
    assert page.headers["content-type"] == "image/png" and page.headers["x-highlight"] == "statement"
    assert 0 < float(page.headers["x-highlight-position"]) < 1
    assert "library" in client.get("/api/source/text", params={"source": KMIT, "page": 2}).json()["text"]
    pdf = client.get("/api/source/pdf", params={"source": KMIT})
    assert pdf.content.startswith(b"%PDF") and pdf.headers["content-disposition"].startswith("inline")


@pytest.mark.parametrize("path", ["info", "page", "text", "pdf"])
def test_paths_outside_the_corpus_are_not_served(client, path):
    response = client.get(f"/api/source/{path}", params={"source": "../reviews.sqlite3"})
    assert response.status_code == 404 and "no longer in the corpus" in response.json()["detail"]


def test_bad_pages_and_damaged_files_are_clear_errors(client, docs):
    assert client.get("/api/source/page", params={"source": KMIT, "page": 99}).status_code == 404
    assert client.get("/api/source/page", params={"source": KMIT, "page": 0}).status_code == 422
    (docs / "broken.pdf").write_bytes(b"not a pdf")
    assert client.get("/api/source/info", params={"source": "broken.pdf"}).status_code == 422


def test_non_latin_file_names_can_be_opened(client, docs):
    make_pdf(docs / "नीति.pdf", [["Policy text."]])
    assert client.get("/api/source/pdf", params={"source": "नीति.pdf"}).status_code == 200


def test_build_failure_is_reported(docs, tmp_path):
    app = server.create_app(lambda: 1 / 0, warm=False, reviews_path=tmp_path / "r.sqlite3", docs_dir=docs)
    test = TestClient(app, base_url="http://localhost")
    assert ask(test).status_code == 503 and test.post("/api/rescan").status_code == 503
    assert test.get("/api/status", params={"wait": True}).status_code == 503
    status = test.get("/api/status").json()
    assert status["state"] == "error" and "ZeroDivisionError" in status["error"]


def test_other_websites_cannot_use_the_api(client):
    assert client.post("/api/rescan", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/rescan", headers={"Origin": "null"}).status_code == 403
    assert client.get("/api/status", headers={"Host": "evil.example"}).status_code == 400
    assert client.post("/api/rescan", headers={"Origin": "http://localhost"}).status_code == 200


@pytest.mark.parametrize("host", ["127.0.0.1:8000", "localhost:8000", "[::1]:8000"])
def test_local_addresses_are_accepted(client, host):
    assert client.get("/api/status", headers={"Host": host}).status_code == 200


def test_page_is_served_with_a_strict_policy_and_compression(client):
    response = client.get("/", headers={"Accept-Encoding": "gzip"})
    assert response.status_code == 200 and response.headers["content-encoding"] == "gzip"
    policy = response.headers["content-security-policy"]
    assert "default-src 'self'" in policy and "script-src" not in policy and response.headers["x-content-type-options"] == "nosniff"


def test_evaluation_result_is_kept_for_the_page_and_the_csv(client, monkeypatch, tmp_path):
    monkeypatch.setattr("evaluate.RUNS_DIR", tmp_path / "runs")
    assert client.get("/api/evaluation").json()["run"] is None
    assert client.get("/api/evaluation.csv").status_code == 409
    run = client.post("/api/evaluation").json()
    assert len(run["rows"]) == 50 and len(run["summary"]) == 4
    assert client.get("/api/evaluation").json()["run"] == run
    assert client.get("/api/evaluation.csv").headers["content-type"].startswith("text/csv")
