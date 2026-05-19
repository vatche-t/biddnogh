from __future__ import annotations

import json
import logging
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

_CREATE_SQL = """
CREATE TABLE IF NOT EXISTS bid_rag (
    run_id       TEXT PRIMARY KEY,
    job_text     TEXT NOT NULL,
    proposal     TEXT NOT NULL,
    platform     TEXT NOT NULL DEFAULT 'upwork',
    outcome      TEXT,
    embedding    TEXT,
    recorded_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS bid_rag_outcome ON bid_rag (outcome);
"""


def _cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(x * x for x in b))
    return dot / (mag_a * mag_b) if mag_a and mag_b else 0.0


class BidRAGStore:
    def __init__(self, db_path: Path, openai_client) -> None:
        self._path = db_path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_CREATE_SQL)
        self._conn.commit()
        self._client = openai_client

    def _embed(self, text: str) -> list[float] | None:
        try:
            # Truncate to ~8000 chars to stay within token limits
            response = self._client.embeddings.create(
                model="text-embedding-3-small",
                input=text[:8000],
                dimensions=512,
            )
            return response.data[0].embedding
        except Exception as exc:
            logger.warning("BidRAGStore._embed failed: %r", exc)
            return None

    def store(self, run_id: str, job_text: str, proposal: str, platform: str = "upwork") -> None:
        embedding = self._embed(job_text)
        try:
            self._conn.execute(
                "INSERT OR REPLACE INTO bid_rag "
                "(run_id, job_text, proposal, platform, embedding, recorded_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    run_id, job_text, proposal, platform,
                    json.dumps(embedding) if embedding else None,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            self._conn.commit()
        except Exception as exc:
            logger.warning("BidRAGStore.store failed: %r", exc)

    def update_outcome(self, run_id: str, outcome: str) -> None:
        try:
            self._conn.execute(
                "UPDATE bid_rag SET outcome = ? WHERE run_id = ?", (outcome, run_id)
            )
            self._conn.commit()
        except Exception as exc:
            logger.warning("BidRAGStore.update_outcome failed: %r", exc)

    def retrieve(
        self,
        job_text: str,
        top_k: int = 3,
        min_outcome: str | None = "responded",
        min_examples: int = 5,
        similarity_threshold: float = 0.50,
    ) -> list[dict]:
        """Return top_k most similar past bids. Returns [] if corpus is too small or no results pass threshold."""
        outcome_levels = {"sent": 1, "responded": 2, "hired": 3}
        min_level = outcome_levels.get(min_outcome or "", 0)

        try:
            rows = self._conn.execute(
                "SELECT run_id, job_text, proposal, platform, outcome, embedding "
                "FROM bid_rag WHERE embedding IS NOT NULL"
            ).fetchall()
        except Exception:
            return []

        # Apply outcome filter
        eligible = []
        for row in rows:
            outcome_level = outcome_levels.get(row["outcome"] or "", 0)
            if min_level and outcome_level < min_level:
                continue
            eligible.append(row)

        # Cold-start guard: not enough labeled examples yet
        if len(eligible) < min_examples:
            logger.debug(
                "BidRAGStore.retrieve: only %d eligible examples (need %d), skipping retrieval",
                len(eligible), min_examples,
            )
            return []

        query_emb = self._embed(job_text)
        if not query_emb:
            return []

        # Score by cosine similarity
        scored = []
        for row in eligible:
            try:
                emb = json.loads(row["embedding"])
                sim = _cosine_sim(query_emb, emb)
                if sim >= similarity_threshold:
                    scored.append((sim, dict(row)))
            except Exception:
                continue

        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        for sim, row in scored[:top_k]:
            results.append({
                "similarity": round(sim, 3),
                "platform": row["platform"],
                "proposal": row["proposal"],
                "outcome": row["outcome"],
            })
        return results
