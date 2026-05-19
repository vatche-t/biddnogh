from __future__ import annotations

import contextvars
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

_cost_context: contextvars.ContextVar[tuple[str, str]] = contextvars.ContextVar(
    "cost_context", default=("", "unknown")
)

# (input_per_1k, output_per_1k, cached_per_1k)
_PRICING: dict[str, tuple[float, float, float]] = {
    "gpt-5.5":          (0.00500, 0.01500, 0.00250),
    "gpt-5.4-mini":     (0.00075, 0.00450, 0.000375),
    "gpt-5":            (0.00075, 0.00450, 0.000375),
    "gpt-4o-mini":      (0.00015, 0.00060, 0.000075),
    "gpt-4o":           (0.00250, 0.01000, 0.001250),
    "gemini-2.5-flash": (0.00030, 0.00250, 0.000150),  # $0.30/$2.50 per 1M
    "gemini-2.5":       (0.00030, 0.00250, 0.000150),
    "gemini":           (0.00030, 0.00250, 0.000150),
}
_DEFAULT_PRICING: tuple[float, float, float] = (0.00250, 0.01000, 0.001250)

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS bid_costs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id        TEXT    NOT NULL,
    node_name     TEXT    NOT NULL,
    model         TEXT    NOT NULL,
    input_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd      REAL    NOT NULL DEFAULT 0.0,
    recorded_at   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS bid_costs_run_id ON bid_costs (run_id);
"""


def _get_pricing(model: str) -> tuple[float, float, float]:
    lower = model.lower()
    for prefix, pricing in _PRICING.items():
        if lower.startswith(prefix) or prefix in lower:
            return pricing
    return _DEFAULT_PRICING


def calculate_cost(
    model: str, input_tokens: int, output_tokens: int, cached_tokens: int
) -> float:
    inp_rate, out_rate, cache_rate = _get_pricing(model)
    uncached = max(0, input_tokens - cached_tokens)
    return (
        uncached * inp_rate / 1000
        + cached_tokens * cache_rate / 1000
        + output_tokens * out_rate / 1000
    )


class CostTracker:
    def __init__(self, db_path: Path) -> None:
        self._path = db_path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.executescript(_CREATE_TABLE_SQL)
        self._conn.commit()

    def record(
        self,
        run_id: str,
        node_name: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int,
    ) -> float:
        cost = calculate_cost(model, input_tokens, output_tokens, cached_tokens)
        try:
            self._conn.execute(
                "INSERT INTO bid_costs "
                "(run_id, node_name, model, input_tokens, output_tokens, cached_tokens, cost_usd, recorded_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id, node_name, model,
                    input_tokens, output_tokens, cached_tokens,
                    cost,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            self._conn.commit()
        except Exception as exc:
            logger.warning("CostTracker.record failed: %r", exc)
        return cost

    def get_run_total(self, run_id: str) -> float:
        try:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(cost_usd), 0.0) FROM bid_costs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            return float(row[0])
        except Exception:
            return 0.0

    def set_context(self, run_id: str, node_name: str) -> None:
        _cost_context.set((run_id, node_name))

    @staticmethod
    def get_context() -> tuple[str, str]:
        return _cost_context.get()
