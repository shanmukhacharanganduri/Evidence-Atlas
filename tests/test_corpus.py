import json

from helpers import make_pdf

import corpus
from corpus import clean_pages, corpus_stamp, load_corpus, split_page, split_sentences


def test_sentence_split_keeps_abbreviations_and_numbering():
    parts = split_sentences("2. Minimum CGPA Requirement\nA student must secure a CGPA of 6.50 or higher to qualify. "
                            "Dr. S. Raghavan chaired the Ph.D. committee meeting today. Another full sentence follows here.")
    assert parts[0] == "2. Minimum CGPA Requirement"
    assert any(part.startswith("Dr. S. Raghavan chaired the Ph.D. committee") for part in parts)
    assert len(parts) == 4


def test_chunks_follow_sentences_and_overlap():
    text = " ".join(f"Sentence number {i} has exactly seven words." for i in range(60))
    chunks = split_page(text, "a.pdf", 3, size=50, overlap=14)
    assert len(chunks) > 1 and all(c.text.endswith(".") and c.page == 3 for c in chunks)
    assert chunks[0].text.splitlines()[-1] in chunks[1].text


def test_page_furniture_is_removed_but_repeated_body_text_is_kept():
    pages = [f"Official Header\nFirst line of page {i}.\nSecond body line is useful.\nThird body line.\n"
             f"Page {i}/9 21-11-2024 01:31:35\nOfficial Footer\n{i}" for i in range(1, 6)]
    for page in clean_pages(pages):
        assert "Official" not in page and "21-11-2024" not in page and "Second body line is useful." in page


def test_document_status_reflects_how_much_can_be_searched(tmp_path):
    text = ["Attendance of 75% is mandatory for every student."]
    make_pdf(tmp_path / "docs" / "full.pdf", [text])
    make_pdf(tmp_path / "docs" / "mixed.pdf", [text, []])
    make_pdf(tmp_path / "docs" / "scan.pdf", [[]])
    (tmp_path / "docs" / "broken.pdf").write_bytes(b"not a pdf")
    for _ in range(2):  # the second pass reads the cache and must agree
        _, records, _ = load_corpus(tmp_path / "docs", tmp_path / "cache")
        assert {r.source: r.status for r in records} == {
            "broken.pdf": "error", "full.pdf": "ok", "mixed.pdf": "partial", "scan.pdf": "no_text"}


def test_uppercase_extension_and_folder_institution(tmp_path):
    make_pdf(tmp_path / "docs" / "kmec_archive" / "kmit" / "RULES.PDF", [["Attendance is mandatory for every student."]])
    chunks, records, _ = load_corpus(tmp_path / "docs", tmp_path / "cache")
    assert records[0].institution == "KMIT" and chunks[0].institution == "KMIT"


def test_only_changed_files_are_extracted_again(tmp_path, monkeypatch):
    docs, cache = tmp_path / "docs", tmp_path / "cache"
    make_pdf(docs / "a.pdf", [["The minimum attendance is 75% in each course."]])
    make_pdf(docs / "b.pdf", [["The library is open on all working days."]])
    _, _, first = load_corpus(docs, cache)
    calls = []
    original = corpus.extract_document
    monkeypatch.setattr(corpus, "extract_document", lambda path, source: calls.append(source) or original(path, source))
    assert load_corpus(docs, cache)[2] == first and calls == []
    make_pdf(docs / "a.pdf", [["The minimum attendance is 65% in each course."]])
    assert load_corpus(docs, cache)[2] != first and calls == ["a.pdf"]


def test_damaged_cache_is_rebuilt(tmp_path):
    docs, cache = tmp_path / "docs", tmp_path / "cache"
    make_pdf(docs / "a.pdf", [["The minimum attendance is 75% in each course."]])
    expected, _, _ = load_corpus(docs, cache)
    manifest = cache / "corpus_manifest.json"
    stored = json.loads(manifest.read_text("utf-8"))
    stored["documents"]["a.pdf"]["record"] = {"unknown_field": 1}
    for damaged in (json.dumps(stored), "[]", "{ truncated"):
        manifest.write_text(damaged, "utf-8")
        assert load_corpus(docs, cache)[0] == expected


def test_control_characters_never_reach_passages(tmp_path, monkeypatch):
    make_pdf(tmp_path / "docs" / "a.pdf", [["placeholder"]])
    record = corpus.DocumentRecord("a.pdf", pages=1)
    monkeypatch.setattr(corpus, "extract_document", lambda *a: (record, [(1, "Attendance\x01 is \x0bmandatory for every student.")]))
    assert load_corpus(tmp_path / "docs", tmp_path / "cache")[0][0].text == "Attendance is mandatory for every student."


def test_registry_sets_institution_and_synthetic_flag(tmp_path):
    make_pdf(tmp_path / "docs" / "demo.pdf", [["Demonstration policy text with enough words."]])
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"demo.pdf": {"institution": "Demo", "synthetic": True}}))
    chunks, records, _ = load_corpus(tmp_path / "docs", tmp_path / "cache", registry)
    assert records[0].synthetic and chunks[0].synthetic and chunks[0].institution == "Demo"


def test_stamp_notices_a_file_moved_between_institutions(tmp_path):
    path = make_pdf(tmp_path / "kmec_archive" / "kmit" / "a.pdf", [["text"]])
    before = corpus_stamp(tmp_path)
    (tmp_path / "kmec_archive" / "ngit").mkdir()
    path.rename(tmp_path / "kmec_archive" / "ngit" / "a.pdf")  # same name, size and modification time
    assert corpus_stamp(tmp_path) != before


def test_missing_folder_is_an_empty_corpus(tmp_path):
    chunks, records, _ = load_corpus(tmp_path / "missing", tmp_path / "cache")
    assert chunks == [] and records == [] and corpus_stamp(tmp_path / "missing") == ()
