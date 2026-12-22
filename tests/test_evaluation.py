from types import SimpleNamespace

import pandas as pd
import pytest

import evaluate as ev
from answering import AnswerResult
from corpus import Chunk


def answered(statement):
    chunk = Chunk("id", "passage", "a.pdf", 1)
    return AnswerResult(query="q", status="answered", statement=statement, citation=chunk, candidates=[SimpleNamespace(chunk=chunk)])


@pytest.mark.parametrize(("statement", "correct"), [
    ("The Moon is made of cheese.", False), ("Attendance is recorded for every lecture.", False), ("A minimum of 75% is mandatory.", True)])
def test_a_valid_citation_does_not_make_an_answer_correct(statement, correct):
    result = answered(statement)
    assert ev.citation_reference_valid(result) and ev.answer_is_correct(result, ["75%"]) is correct


def test_abstaining_is_not_a_correct_positive_answer():
    assert not ev.answer_is_correct(AnswerResult(query="q", status="insufficient_evidence"), ["75%"])


def test_summary_scores_positive_and_negative_cases_separately():
    def row(label, hit, abstained):
        values = {"Hit": hit, "MRR": float(hit), "Answer Correct": hit, "Abstained": abstained}
        return {"Label": label, **{f"{name} {metric}": value for name in ev.METHODS for metric, value in values.items()}}
    summary = ev.summarise(pd.DataFrame([row("Evidence expected", 1, 0), row("No evidence expected", 0, 1)]))
    assert summary["Hybrid"]["recall_at_5"] == 1.0 and summary["Hybrid"]["correct_abstentions"] == 1


def test_benchmark_is_labelled():
    assert all(case[4] for case in ev.BENCHMARK if case[3] == "Evidence expected")
    assert sum(case[3] == "No evidence expected" for case in ev.BENCHMARK) >= 10
