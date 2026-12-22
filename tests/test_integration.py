"""Real models on the bundled corpus: `python -m pytest -m integration` (downloads the models once)."""
import pytest

from evaluate import run_evaluation, summarise
from rag_pipeline import build_rag

pytestmark = pytest.mark.integration
DEMO = "KMEC (synthetic demo)"


@pytest.fixture(scope="module")
def rag():
    return build_rag()


@pytest.mark.parametrize("scope", [None, DEMO])
@pytest.mark.parametrize("question", ["What attendance percentage is mandatory?", "What Attendance Percentage Is Mandatory?"])
def test_attendance_answer_states_the_rule(rag, question, scope):
    assert "minimum attendance of 75%" in rag.answer(question, institution=scope).statement


def test_nonexistent_entity_abstains(rag):
    assert rag.answer("Which department owns the Novalux asteroid laboratory?").status == "insufficient_evidence"


def test_scoped_search_never_leaves_the_institution(rag):
    results = rag.search("minimum attendance required for examinations", "Hybrid + Reranker", institution="KMIT")
    assert results and {r.chunk.institution for r in results} == {"KMIT"}


def test_benchmark_quality_does_not_regress(rag):
    summary = summarise(run_evaluation(rag, save=False))
    assert summary["Hybrid"]["recall_at_5"] == 1.0 and summary["Hybrid"]["answer_correct"] >= 0.875
    assert summary["Hybrid"]["correct_abstentions"] == summary["negative_cases"]
