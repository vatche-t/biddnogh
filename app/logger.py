from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from app.costs import CostTracker
from app.workflow import BidWorkflowState

logger = logging.getLogger(__name__)


class RunLogger:
    def __init__(self, log_path: Path, cost_tracker: CostTracker | None = None) -> None:
        self._path = log_path
        self._cost_tracker = cost_tracker
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, state: BidWorkflowState, *, prompt_version: str | None = None) -> None:
        try:
            quality = state.get("quality", {})
            analysis = state.get("analysis", {})
            draft = state.get("draft", {})
            request = state.get("request", {})
            total_cost = (
                self._cost_tracker.get_run_total(state.get("run_id") or "")
                if self._cost_tracker else None
            )
            entry = {
                "run_id": state.get("run_id"),
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "platform": analysis.get("platform"),
                "job_type": analysis.get("job_type", "unknown"),
                "tone": request.get("tone"),
                "revision_count": state.get("revision_count", 0),
                "oscillated": state.get("oscillating", False),
                "quality_passed": quality.get("passed"),
                "quality_score": quality.get("score", 0.0),
                "error_count": len(quality.get("errors", [])),
                "warning_count": len(quality.get("warnings", [])),
                "word_count": len((draft.get("copy_ready_text") or "").split()),
                "node_timings_ms": state.get("node_timings", {}),
                "model": request.get("model"),
                "prompt_version": prompt_version,
                "total_cost_usd": total_cost,
            }
            with self._path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception as exc:
            logger.warning("RunLogger.log failed: %r", exc)
