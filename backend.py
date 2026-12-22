"""Lifecycle and caches of the retrieval backend, independent of HTTP."""
from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from pdf_pages import RenderedPage

logger = logging.getLogger("evidence_atlas")
PAGE_CACHE_BYTES = 32 * 1024 * 1024


class EvaluationRunning(RuntimeError):
    """A benchmark run is already in progress."""


class Backend:
    """Builds the retrieval backend once and rebuilds it when the corpus changes.

    A rebuild happens beside the running index, which keeps answering until the new one is ready and stays in
    place if the rebuild fails.
    """

    def __init__(self, factory: Callable[[], Any], stamp: Callable[[], object]) -> None:
        self._factory, self._current_stamp = factory, stamp
        self._build_lock = threading.Lock()
        self._coverage_lock = threading.Lock()
        self._evaluation_lock = threading.Lock()
        self._page_lock = threading.Lock()
        self._rag: Any = None
        self._stamp: object = None
        self._coverage: dict[tuple[str, str], tuple[list[dict], list[dict]]] = {}
        self._pages: OrderedDict[tuple, RenderedPage] = OrderedDict()
        self._page_bytes = 0
        self.evaluation: Any = None
        self.error = ""

    # ------------------------------------------------------------------ index

    def peek(self) -> Any:
        return self._rag

    def get(self) -> Any:
        stamp = self._current_stamp()
        if self._rag is not None and stamp == self._stamp:
            return self._rag
        with self._build_lock:
            if self._rag is None or stamp != self._stamp:
                self._build(stamp)
            return self._rag

    def rebuild(self) -> Any:
        """Re-read the corpus now, also retrying models that failed to load earlier."""
        with self._build_lock:
            if self._rag is not None and self._rag.models.errors:
                self._rag.models.reset_errors()
                self._coverage.clear()  # computed without a model, so worth recomputing
            rag = self._build(self._current_stamp())
            rag.prepare()
            return rag

    def _build(self, stamp: object) -> Any:
        try:
            rag = self._factory()
        except Exception as error:
            self.error = f"{type(error).__name__}: {error}"
            logger.exception("The evidence index could not be built")
            raise
        changed = self._rag is None or rag.index_version != self._rag.index_version
        self._rag, self._stamp, self.error = rag, stamp, ""
        if changed:
            self._coverage.clear()
            self.evaluation = None
            with self._page_lock:
                self._pages.clear()
                self._page_bytes = 0
        return rag

    def warm(self) -> None:
        """Build the index and load the models ahead of the first question. Failures surface via /api/status."""
        try:
            self.get().prepare()
        except Exception:
            logger.warning("Warm-up did not finish; the next request will retry", exc_info=True)

    # ------------------------------------------------------------------ derived results

    def cached_coverage(self, rag: Any, scope: str) -> tuple[list[dict], list[dict]] | None:
        return self._coverage.get((rag.index_version, scope))

    def coverage(self, rag: Any, scope: str) -> tuple[list[dict], list[dict]]:
        """Coverage rows and review alerts. The result only depends on the index, so it is computed once."""
        with self._coverage_lock:
            result = self.cached_coverage(rag, scope)
            if result is None:
                result = (rag.criterion_coverage(scope), rag.governance_gaps(scope))
                self._coverage[(rag.index_version, scope)] = result
            return result

    def evaluate(self, run: Callable[[], Any]) -> Any:
        if not self._evaluation_lock.acquire(blocking=False):
            raise EvaluationRunning
        try:
            self.evaluation = run()
            return self.evaluation
        finally:
            self._evaluation_lock.release()

    def page(self, rag: Any, source: str, page: int, statement: str, terms: tuple[str, ...]) -> RenderedPage:
        key = (rag.index_version, source, page, statement, terms)
        with self._page_lock:
            if key in self._pages:
                self._pages.move_to_end(key)
                return self._pages[key]
        rendered = rag.render_page(source, page, statement, terms)
        with self._page_lock:
            if key not in self._pages:
                self._pages[key] = rendered
                self._page_bytes += len(rendered.data)
            while self._page_bytes > PAGE_CACHE_BYTES:
                self._page_bytes -= len(self._pages.popitem(last=False)[1].data)
        return rendered
