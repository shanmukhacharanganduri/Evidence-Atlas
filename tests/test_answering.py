from types import SimpleNamespace

import pytest

from answering import NO_EVIDENCE_RESPONSE, AnswerResult, cut_penalty, entity_terms, required_value_patterns, select_answer
from corpus import Chunk

ATTENDANCE = ("Attendance and Condonation Attendance is recorded for every scheduled lecture and studio session. "
              "A minimum attendance of 75% in each registered course is mandatory for the end-semester examination.")


def result(text, n=1, source="a.pdf", page=1):
    return SimpleNamespace(chunk=Chunk(f"{source}::p{page}::c{n}", text, source, page), score=1.0)


def constant(score):
    return lambda query, statements: [score] * len(statements)


def test_the_answer_carries_the_value_the_question_asks_for():
    selection, _ = select_answer("What attendance percentage is mandatory?", [result(ATTENDANCE)])
    assert selection and "75%" in selection.statement and "recorded for every" not in selection.statement


@pytest.mark.parametrize(("question", "needs_value"), [
    ("What attendance percentage is mandatory?", True), ("What is the duty officer phone number?", True),
    ("What student-to-faculty ratio applies?", True), ("Who chaired the Senate meeting?", False)])
def test_value_requirements_by_question_type(question, needs_value):
    assert bool(required_value_patterns(question)) is needs_value


def test_unknown_entity_abstains_even_when_the_model_is_confident():
    chunk = result("The research department conducts laboratory sessions for students every semester.")
    selection, reason = select_answer("Which department owns the Novalux asteroid laboratory?", [chunk], scorer=constant(9.0))
    assert selection is None and "novalux" in reason


def test_irrelevant_statements_abstain():
    chunk = result("The library is open from nine in the morning until five in the evening on all working days.")
    assert select_answer("What does the library offer?", [chunk], scorer=constant(-9.0))[0] is None


@pytest.mark.parametrize("question", ["What Attendance Percentage Is Mandatory?", "WHAT ATTENDANCE PERCENTAGE IS MANDATORY?"])
def test_title_case_and_capitals_are_not_read_as_names(question):
    selection, _ = select_answer(question, [result(ATTENDANCE)], is_known=lambda word: True)
    assert selection and "75%" in selection.statement


def test_title_case_still_catches_words_the_corpus_has_never_seen():
    assert entity_terms("Who Owns The Novalux Laboratory?", lambda word: word != "novalux") == ["novalux"]
    assert entity_terms("What is the Zephyrian tritium protocol?") == ["zephyrian"]
    assert entity_terms("Who chaired the IQAC meeting?") == []


def test_whole_sentences_beat_equally_relevant_fragments():
    fragment = result("above clause 2 in mandatory attendance the relaxation is 73% for the students of the University and", 1)
    whole = result("A minimum attendance of 75% is mandatory for the examination.", 2, "b.pdf")
    selection, _ = select_answer("What attendance percentage is mandatory?", [fragment, whole], scorer=constant(5.0))
    assert selection and selection.chunk.source == "b.pdf" and selection.rank == 2
    assert cut_penalty('He said "yes."') == 0


def test_unavailable_scorer_falls_back_to_word_overlap():
    selection, _ = select_answer("What attendance percentage is mandatory?", [result(ATTENDANCE)], scorer=lambda q, s: None)
    assert selection and "75%" in selection.statement


def test_formatted_answer_carries_its_citation():
    answered = AnswerResult(query="q", status="answered", statement="Fact.", citation=Chunk("x", "text", "a.pdf", 2))
    assert answered.formatted() == "Fact. [Source: a.pdf, Page: 2]"
    assert AnswerResult(query="q", status="insufficient_evidence").formatted() == NO_EVIDENCE_RESPONSE
