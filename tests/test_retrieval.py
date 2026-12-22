import pytest
from helpers import make_pdf

import rag_pipeline
from rag_pipeline import RETRIEVAL_METHODS, AccreditationRAG, ModelRegistry

QUESTION = "What minimum attendance is mandatory?"


def offline(_name):
    raise OSError("offline")


@pytest.fixture
def offline_rag(docs, tmp_path, monkeypatch):
    monkeypatch.setattr(rag_pipeline, "_load_embedder", offline)
    monkeypatch.setattr(rag_pipeline, "_load_cross_encoder", offline)
    return AccreditationRAG(docs_dir=docs, cache_dir=tmp_path / "cache", registry_path=None, models=ModelRegistry())


@pytest.mark.parametrize("method", RETRIEVAL_METHODS)
def test_every_method_finds_the_passage_and_stays_in_scope(rag, method):
    results = rag.search("minimum attendance mandatory examination", method, institution="NGIT")
    assert "65%" in results[0].chunk.text and {r.chunk.institution for r in results} == {"NGIT"}


def test_unknown_method_is_rejected(rag):
    with pytest.raises(ValueError, match="Unknown retrieval method"):
        rag.search("x", "Magic")


def test_answer_cites_the_right_page_and_is_not_computed_twice(rag, models):
    first = rag.answer(QUESTION, institution="KMIT")
    assert first.answered and "75%" in first.statement
    assert (first.citation.source, first.citation.page) == ("kmec_archive/kmit/attendance.pdf", 1)
    scored = models.scored
    assert rag.answer(f"  {QUESTION} ", institution="KMIT").statement == first.statement
    assert models.scored == scored
    assert "65%" in rag.answer(QUESTION, institution="NGIT").statement  # the cache is keyed by scope


def test_mixed_institutions_are_disclosed(rag):
    assert any("several institutions" in note for note in rag.answer(QUESTION).notices)


def test_missing_models_degrade_to_lexical_search_and_say_so(offline_rag):
    result = offline_rag.answer(QUESTION, institution="KMIT")
    assert result.answered and "75%" in result.statement
    assert len(result.notices) == 2 and all("unavailable" in note for note in result.notices)


def test_embedding_model_failure_with_a_saved_index_does_not_break_search(docs, tmp_path, models, monkeypatch):
    AccreditationRAG(docs_dir=docs, cache_dir=tmp_path / "cache", registry_path=None, models=models).prepare()
    monkeypatch.setattr(rag_pipeline, "_load_embedder", offline)
    monkeypatch.setattr(rag_pipeline, "_load_cross_encoder", offline)
    rag = AccreditationRAG(docs_dir=docs, cache_dir=tmp_path / "cache", registry_path=None, models=ModelRegistry())
    assert rag.answer(QUESTION, institution="KMIT").answered  # vectors exist, but the question cannot be embedded


def test_model_failures_are_not_retried_until_reset(offline_rag, monkeypatch):
    attempts = []
    monkeypatch.setattr(rag_pipeline, "_load_cross_encoder", lambda name: attempts.append(name) or offline(name))
    for _ in range(3):
        offline_rag.search(QUESTION, "BM25 + Reranker")
    assert len(attempts) == 1
    offline_rag.models.reset_errors()
    offline_rag.search(QUESTION, "BM25 + Reranker")
    assert len(attempts) == 2


def test_search_failure_is_an_error_state_not_missing_evidence(rag, monkeypatch):
    monkeypatch.setattr(rag, "search", lambda *a, **k: 1 / 0)
    result = rag.answer("anything")
    assert result.status == "processing_error" and "ZeroDivisionError" in result.error


def test_adding_a_document_embeds_only_the_new_text(docs, build, models):
    build().prepare()
    models.embedded.clear()
    make_pdf(docs / "new.pdf", [["The hostel closes at ten in the evening every day."]])
    build().prepare()
    assert models.embedded == ["The hostel closes at ten in the evening every day.", "warm up"]


def test_coverage_needs_topic_and_value_in_one_statement(rag):
    rows = {row["Criterion"]: row for row in rag.criterion_coverage("KMIT")}
    assert rows["Attendance Policy"]["Evidence strength"] == "Located" and "75%" in rows["Attendance Policy"]["Finding"]
    assert rows["Library Resources"]["Evidence strength"] == "No evidence located"  # opening hours are no collection size


def test_coverage_without_the_reranker_is_never_reported_as_located(offline_rag):
    strengths = {row["Evidence strength"] for row in offline_rag.criterion_coverage("KMIT")}
    assert strengths == {"Partial match", "No evidence located"}


def test_alerts_compare_values_only_within_one_institution(docs, build):
    assert not [a for a in build().governance_gaps() if a["level"] == "Potential variation"]
    make_pdf(docs / "kmec_archive" / "kmit" / "lab.pdf", [["Minimum attendance is 80% for laboratory courses."]])
    (alert,) = [a for a in build().governance_gaps() if a["level"] == "Potential variation"]
    assert alert["institution"] == "KMIT" and "75%" in alert["message"] and "80%" in alert["message"]


def test_scan_only_institutions_can_still_be_selected(rag):
    assert rag.institutions == ["CBIT", "KMIT", "NGIT", "Unspecified"]


@pytest.mark.parametrize("source", ["../secret.pdf", "/etc/passwd", "notes.txt", "missing.pdf", ""])
def test_source_paths_stay_inside_the_corpus(rag, docs, source):
    (docs.parent / "secret.pdf").write_bytes(b"%PDF")
    (docs / "notes.txt").write_text("x")
    with pytest.raises(FileNotFoundError):
        rag.source_path(source)


def test_empty_corpus_is_usable(tmp_path, models):
    rag = AccreditationRAG(docs_dir=tmp_path, cache_dir=tmp_path / "cache", registry_path=None, models=models)
    rag.prepare()
    assert rag.answer("anything").status == "insufficient_evidence" and rag.governance_gaps() == []
