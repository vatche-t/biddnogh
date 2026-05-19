from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)

OutcomeStatus = Literal["sent", "responded", "hired"]

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS bid_outcomes (
    run_id      TEXT PRIMARY KEY,
    status      TEXT NOT NULL,
    notes       TEXT,
    recorded_at TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
"""


class OutcomeTracker:
    def __init__(self, db_path: Path) -> None:
        self._path = db_path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(_CREATE_TABLE_SQL)
        self._conn.commit()

    def upsert(self, run_id: str, status: str, notes: str | None = None) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        try:
            existing = self._conn.execute(
                "SELECT recorded_at FROM bid_outcomes WHERE run_id = ?", (run_id,)
            ).fetchone()
            if existing:
                self._conn.execute(
                    "UPDATE bid_outcomes SET status=?, notes=?, updated_at=? WHERE run_id=?",
                    (status, notes, now, run_id),
                )
            else:
                self._conn.execute(
                    "INSERT INTO bid_outcomes (run_id, status, notes, recorded_at, updated_at) VALUES (?,?,?,?,?)",
                    (run_id, status, notes, now, now),
                )
            self._conn.commit()
        except Exception as exc:
            logger.warning("OutcomeTracker.upsert failed: %r", exc)
        return self.get(run_id) or {"run_id": run_id, "status": status, "notes": notes, "recorded_at": now, "updated_at": now}

    def get(self, run_id: str) -> dict | None:
        try:
            row = self._conn.execute(
                "SELECT * FROM bid_outcomes WHERE run_id = ?", (run_id,)
            ).fetchone()
            return dict(row) if row else None
        except Exception:
            return None

    def list_recent(self, limit: int = 50) -> list[dict]:
        try:
            rows = self._conn.execute(
                "SELECT * FROM bid_outcomes ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        except Exception:
            return []
