"""Human review decisions for coverage rows, kept in a small SQLite file.

A decision is tied to the exact evidence the reviewer saw. If a later coverage run locates something else for
the same criterion, the decision is still shown but flagged as stale, so it is never silently carried over.
"""
from __future__ import annotations

import hashlib
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

NOT_REVIEWED = "Not reviewed"
VERIFIED = "Verified"
DECISIONS = (NOT_REVIEWED, VERIFIED, "Needs follow-up", "Rejected")
_NEEDS_EVIDENCE = (VERIFIED, "Rejected")

_SCHEMA = """CREATE TABLE IF NOT EXISTS reviews (
    scope TEXT NOT NULL, criterion TEXT NOT NULL, decision TEXT NOT NULL, note TEXT NOT NULL,
    reviewer TEXT NOT NULL, evidence TEXT NOT NULL, reviewed_at TEXT NOT NULL,
    PRIMARY KEY (scope, criterion))"""


def evidence_key(row: dict) -> str:
    parts = "\x1f".join(str(row.get(key, "")) for key in ("source", "page", "Finding")) if row.get("source") else ""
    return hashlib.sha256(parts.encode("utf-8", "replace")).hexdigest()


class ReviewStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self._path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute(_SCHEMA)
        return connection

    def save(self, scope: str, row: dict, decision: str, note: str = "", reviewer: str = "") -> None:
        """Record a decision about a coverage row. "Not reviewed" removes the earlier decision."""
        if decision not in DECISIONS:
            raise ValueError(f"Unknown review decision: {decision}")
        if decision in _NEEDS_EVIDENCE and not row.get("source"):
            raise ValueError(f'"{decision}" needs located evidence. Use "Needs follow-up" for a criterion without any.')
        with self._lock, closing(self._connect()) as connection, connection:
            if decision == NOT_REVIEWED:
                connection.execute("DELETE FROM reviews WHERE scope = ? AND criterion = ?", (scope, row["Criterion"]))
            else:
                connection.execute(
                    "INSERT OR REPLACE INTO reviews VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (scope, row["Criterion"], decision, note.strip(), reviewer.strip(), evidence_key(row),
                     datetime.now(UTC).isoformat(timespec="seconds")))

    def apply(self, scope: str, rows: list[dict]) -> list[dict]:
        """Copies of `rows` with the recorded decisions merged in."""
        with self._lock, closing(self._connect()) as connection:
            saved = {r["criterion"]: r for r in connection.execute("SELECT * FROM reviews WHERE scope = ?", (scope,))}
        merged = []
        for row in rows:
            review = saved.get(row["Criterion"])
            merged.append({
                **row,
                "Review": review["decision"] if review else NOT_REVIEWED,
                "review_note": review["note"] if review else "",
                "reviewer": review["reviewer"] if review else "",
                "reviewed_at": review["reviewed_at"] if review else "",
                "review_stale": bool(review and review["evidence"] != evidence_key(row)),
            })
        return merged
