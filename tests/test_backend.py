import threading
from types import SimpleNamespace

import pytest

from backend import Backend, EvaluationRunning
from pdf_pages import RenderedPage


class Rag:
    def __init__(self, version="v1"):
        self.index_version, self.models = version, SimpleNamespace(errors={}, reset_errors=lambda: self.models.errors.clear())
        self.prepared = self.coverage_runs = self.renders = 0

    def prepare(self):
        self.prepared += 1

    def criterion_coverage(self, _scope):
        self.coverage_runs += 1
        return [{"Criterion": "x"}]

    def governance_gaps(self, _scope):
        return []

    def render_page(self, *_args):
        self.renders += 1
        return RenderedPage(b"x" * 100, "image/png", "none")


class World:
    """A corpus whose stamp and index version the test controls."""

    def __init__(self):
        self.stamp, self.version, self.fail, self.builds = 1, "v1", False, 0
        self.backend = Backend(self.build, lambda: self.stamp)

    def build(self):
        self.builds += 1
        if self.fail:
            raise RuntimeError("disk full")
        return Rag(self.version)


@pytest.fixture
def world():
    return World()


def test_index_is_built_once_until_the_corpus_changes(world):
    first = world.backend.get()
    assert world.backend.get() is first and world.builds == 1
    world.stamp = 2
    assert world.backend.get() is not first and world.builds == 2


def test_parallel_first_requests_share_one_build(world):
    threads = [threading.Thread(target=world.backend.get) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert world.builds == 1


def test_a_failed_rescan_keeps_the_working_index(world):
    working = world.backend.get()
    world.fail = True
    with pytest.raises(RuntimeError):
        world.backend.rebuild()
    assert world.backend.peek() is working and "disk full" in world.backend.error
    assert world.backend.get() is working
    world.fail = False
    world.backend.rebuild()
    assert world.backend.error == ""


def test_coverage_is_reused_until_the_index_changes(world):
    rag = world.backend.get()
    assert world.backend.coverage(rag, "KMIT") is world.backend.coverage(rag, "KMIT") and rag.coverage_runs == 1
    world.backend.rebuild()  # same content, so the result still holds
    assert world.backend.cached_coverage(world.backend.get(), "KMIT")
    world.version = "v2"
    assert world.backend.cached_coverage(world.backend.rebuild(), "KMIT") is None


def test_rescan_retries_failed_models_and_drops_degraded_coverage(world):
    rag = world.backend.get()
    rag.models.errors["reranker"] = "offline"
    world.backend.coverage(rag, "KMIT")
    world.backend.rebuild()
    assert rag.models.errors == {} and world.backend.cached_coverage(world.backend.get(), "KMIT") is None


def test_page_cache_is_bounded_by_size(world, monkeypatch):
    monkeypatch.setattr("backend.PAGE_CACHE_BYTES", 250)
    rag = world.backend.get()
    for page in (1, 1, 2, 3, 1):  # page 1 is evicted when page 3 arrives
        world.backend.page(rag, "a.pdf", page, "", ())
    assert rag.renders == 4


def test_only_one_evaluation_runs_at_a_time(world):
    def nested():
        with pytest.raises(EvaluationRunning):
            world.backend.evaluate(lambda: "second")
        return "first"
    assert world.backend.evaluate(nested) == "first"
    assert world.backend.evaluate(lambda: "third") == "third"


def test_warm_up_failure_is_recorded_not_raised(world):
    world.fail = True
    world.backend.warm()
    assert "disk full" in world.backend.error
