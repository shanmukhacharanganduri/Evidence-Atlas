"""Exact cosine search over passage embeddings, stored in one file.

The corpus is a few thousand passages, so a brute-force matrix product takes well under a millisecond and
needs no vector database. Vectors are keyed by the passage text, so adding, moving or relabelling a
document only embeds text that has not been seen before.
"""
from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

Encoder = Callable[[list[str]], np.ndarray]  # returns one L2-normalised row per text


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:32]


def _load(path: Path, model_name: str) -> dict[str, np.ndarray]:
    try:
        with np.load(path, allow_pickle=False) as stored:
            if str(stored["model"]) != model_name:
                return {}
            return dict(zip(stored["keys"].tolist(), stored["vectors"], strict=True))
    except Exception:  # missing, truncated or from another version: the store is only a cache
        return {}


def _save(path: Path, model_name: str, vectors: dict[str, np.ndarray]) -> None:
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with temporary.open("wb") as handle:
            np.savez(handle, model=np.array(model_name), keys=np.array(list(vectors)), vectors=np.stack(list(vectors.values())))
        temporary.replace(path)
    except OSError:
        temporary.unlink(missing_ok=True)


def build_matrix(texts: Sequence[str], encode: Encoder, path: Path, model_name: str) -> np.ndarray:
    """Return one embedding row per text, encoding only texts missing from the store at `path`."""
    keys = [_digest(text) for text in texts]
    known = _load(path, model_name)
    missing = {key: text for key, text in zip(keys, texts, strict=True) if key not in known}
    if missing:
        known.update(zip(missing, np.asarray(encode(list(missing.values())), dtype=np.float32), strict=True))
    current = {key: known[key] for key in keys}
    if missing or len(current) != len(known):  # also drops vectors of removed passages
        _save(path, model_name, current)
    return np.stack([current[key] for key in keys])


def top_matches(scores: np.ndarray, top_k: int, allowed: np.ndarray | None = None) -> list[int]:
    """Indices of the `top_k` highest scores, best first, optionally limited to the `allowed` indices."""
    pool = np.arange(len(scores)) if allowed is None else allowed
    if len(pool) == 0 or top_k <= 0:
        return []
    values = scores[pool]
    if top_k < len(pool):
        kept = np.argpartition(-values, top_k - 1)[:top_k]
        pool, values = pool[kept], values[kept]
    return [int(i) for i in pool[np.lexsort((pool, -values))]]
