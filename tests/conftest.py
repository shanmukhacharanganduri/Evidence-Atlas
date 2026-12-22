import sys
import zlib
from pathlib import Path

import numpy as np
import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

from helpers import make_pdf  # noqa: E402

from answering import tokens  # noqa: E402
from rag_pipeline import AccreditationRAG, ModelRegistry  # noqa: E402


class FakeModels(ModelRegistry):
    """Deterministic stand-ins for the two models: word overlap instead of learned similarity."""

    def __init__(self) -> None:
        super().__init__()
        self.embedded: list[str] = []
        self.scored = 0

    def embed(self, texts):
        self.embedded.extend(texts)
        rows = np.zeros((len(texts), 256), dtype=np.float32)
        for row, text in zip(rows, texts):
            for word in tokens(text):
                row[zlib.crc32(word.encode()) % 256] += 1
        return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-9)

    def relevance(self, query, texts):
        if not texts:
            return None
        self.scored += len(texts)
        words = set(tokens(query))
        return [20 * len(words & set(tokens(text))) / max(1, len(words)) - 10 for text in texts]


CORPUS = {
    "kmec_archive/kmit/attendance.pdf": [["A minimum attendance of 75% is mandatory for every examination at KMIT."],
                                         ["The library is open from nine until five on all working days."]],
    "kmec_archive/ngit/attendance.pdf": [["A minimum attendance of 65% is mandatory for every examination at NGIT."]],
    "kmec_archive/kmit/grievance.pdf": [["Every grievance must be resolved within 7 days of receipt by the committee."]],
    "scan.pdf": [[]],
}


@pytest.fixture
def docs(tmp_path) -> Path:
    for name, pages in CORPUS.items():
        make_pdf(tmp_path / "docs" / name, pages)
    for index in range(5):  # BM25 needs a few unrelated documents for positive term weights
        make_pdf(tmp_path / "docs" / "kmec_archive" / "cbit" / f"notice{index}.pdf", [[f"Canteen hours and parking notice number {index} for visitors."]])
    return tmp_path / "docs"


@pytest.fixture
def models() -> FakeModels:
    return FakeModels()


@pytest.fixture
def build(docs, tmp_path, models):
    return lambda: AccreditationRAG(docs_dir=docs, cache_dir=tmp_path / "cache", registry_path=None, models=models)


@pytest.fixture
def rag(build) -> AccreditationRAG:
    return build()
