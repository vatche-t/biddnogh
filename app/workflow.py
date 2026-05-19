from __future__ import annotations

import logging
import time
from typing import Annotated, Literal

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.schemas import (
    BidDraft,
    GenerateBidRequest,
    GenerateBidResponse,
    JobAnalysis,
    JobScore,
    ProfileMatch,
    QualityReport,
    ResearchSummary,
)

logger = logging.getLogger(__name__)


def _merge_dicts(a: dict, b: dict) -> dict:
    return {**a, **b}


def _concat_lists(a: list, b: list) -> list:
    return a + b


class BidWorkflowState(BaseModel):
    request: dict
    run_id: str
    revision_count: int = 0
    analysis: dict | None = None
    research: dict | None = None
    draft: dict | None = None
    quality: dict | None = None
    job_score: dict | None = None
    skipped: bool = False
    match: dict | None = None
    polish_count: int = 0
    oscillating: bool = False
    node_timings: Annotated[dict, _merge_dicts] = Field(default_factory=dict)
    revision_history: Annotated[list[dict], _concat_lists] = Field(default_factory=list)


ACTIONABLE_WARNING_MARKERS = (
    "reviewer note:",
    "length",
    "proof",
    "call to action",
    "tone",
    "hook",
    "specific",
    "question",
    "concise",
    "word",
)


def _has_actionable_warnings(warnings: list[str]) -> bool:
    return any(
        any(marker in warning.lower() for marker in ACTIONABLE_WARNING_MARKERS)
        for warning in warnings
    )


def build_bid_workflow(agent: object):
    def score_node(state: BidWorkflowState) -> dict:
        t0 = time.monotonic()
        logger.info("node=score run_id=%s", state.run_id)
        request = GenerateBidRequest.model_validate(state.request)
        agent._cost_tracker.set_context(state.run_id, "score")  # type: ignore[attr-defined]
        job_score = agent.score_job(request)  # type: ignore[attr-defined]
        skipped = job_score.bid_worthiness < 0.3
        if skipped:
            logger.info(
                "score_node: skipping run_id=%s bid_worthiness=%.2f reason=%s",
                state.run_id, job_score.bid_worthiness, job_score.skip_reason,
            )
        latency_ms = round((time.monotonic() - t0) * 1000)
        logger.info(
            "node=score done run_id=%s latency_ms=%d bid_worthiness=%.2f skipped=%s",
            state.run_id, latency_ms, job_score.bid_worthiness, skipped,
        )
        return {"job_score": job_score.model_dump(), "skipped": skipped, "node_timings": {"score": latency_ms}}

    def route_after_score(state: BidWorkflowState) -> Literal["analyze", "__end__"]:
        if state.skipped:
            return END
        return "analyze"

    def analyze_node(state: BidWorkflowState) -> dict:
        t0 = time.monotonic()
        logger.info("node=analyze run_id=%s", state.run_id)
        request = GenerateBidRequest.model_validate(state.request)
        agent._cost_tracker.set_context(state.run_id, "analyze")  # type: ignore[attr-defined]
        analysis = agent.analyze_job(request)  # type: ignore[attr-defined]
        latency_ms = round((time.monotonic() - t0) * 1000)
        logger.info(
            "node=analyze done run_id=%s latency_ms=%d job_type=%s",
            state.run_id, latency_ms, analysis.job_type,
        )
        return {"analysis": analysis.model_dump(), "node_timings": {"analyze": latency_ms}}

    def research_node(state: BidWorkflowState) -> dict:
        t0 = time.monotonic()
        logger.info("node=research run_id=%s", state.run_id)
        request = GenerateBidRequest.model_validate(state.request)
        analysis = JobAnalysis.model_validate(state.analysis)
        agent._cost_tracker.set_context(state.run_id, "research")  # type: ignore[attr-defined]
        research = agent.research_job(request, analysis)  # type: ignore[attr-defined]
        latency_ms = round((time.monotonic() - t0) * 1000)
        logger.info(
            "node=research done run_id=%s latency_ms=%d findings_count=%d",
            state.run_id, latency_ms, len(research.findings),
        )
        return {"research": research.model_dump(), "node_timings": {"research": latency_ms}}

    def match_node(state: BidWorkflowState) -> dict:
        t0 = time.monotonic()
        logger.info("node=match run_id=%s", state.run_id)
        analysis = JobAnalysis.model_validate(state.analysis)
        research = ResearchSummary.model_validate(state.research)
        agent._cost_tracker.set_context(state.run_id, "match")  # type: ignore[attr-defined]
        match = agent.match_profile(analysis, research)  # type: ignore[attr-defined]
        latency_ms = round((time.monotonic() - t0) * 1000)
        logger.info(
            "node=match done run_id=%s latency_ms=%d fit_score=%.2f",
            state.run_id, latency_ms, match.fit_score,
        )
        return {"match": match.model_dump(), "node_timings": {"match": latency_ms}}

    def write_node(state: BidWorkflowState) -> dict:
        t0 = time.monotonic()
        logger.info("node=write run_id=%s", state.run_id)
        request = GenerateBidRequest.model_validate(state.request)
        analysis = JobAnalysis.model_validate(state.analysis)
        research = ResearchSummary.model_validate(state.research)
        match = ProfileMatch.model_validate(state.match) if state.match else None
        agent._cost_tracker.set_context(state.run_id, "write")  # type: ignore[attr-defined]
        draft = agent.write_bid(request, analysis, research, match)  # type: ignore[attr-defined]
        latency_ms = round((time.monotonic() - t0) * 1000)
        logger.info(
            "node=write done run_id=%s latency_ms=%d word_count=%d",
            state.run_id, latency_ms, len(draft.copy_ready_text.split()),
        )
        return {"draft": draft.model_dump(), "node_timings": {"write": latency_ms}}

    def quality_node(state: BidWorkflowState) -> dict:
        t0 = time.monotonic()
        logger.info("node=quality run_id=%s", state.run_id)
        request = GenerateBidRequest.model_validate(state.request)
        analysis = JobAnalysis.model_validate(state.analysis)
        draft = BidDraft.model_validate(state.draft)
        agent._cost_tracker.set_context(state.run_id, "quality")  # type: ignore[attr-defined]
        quality = agent.check_quality(request, draft, analysis)  # type: ignore[attr-defined]
        latency_ms = round((time.monotonic() - t0) * 1000)
        logger.info(
            "node=quality done run_id=%s latency_ms=%d passed=%s score=%.2f",
            state.run_id, latency_ms, quality.passed, quality.score,
        )
        return {"quality": quality.model_dump(), "node_timings": {"quality": latency_ms}}

    def revise_node(state: BidWorkflowState) -> dict:
        t0 = time.monotonic()
        logger.info("node=revise run_id=%s revision=%d", state.run_id, state.revision_count)
        request = GenerateBidRequest.model_validate(state.request)
        analysis = JobAnalysis.model_validate(state.analysis)
        research = ResearchSummary.model_validate(state.research)
        draft = BidDraft.model_validate(state.draft)
        quality = QualityReport.model_validate(state.quality)

        new_entry = {
            "revision_count": state.revision_count,
            "errors": quality.errors,
            "warnings": quality.warnings,
        }
        full_history = list(state.revision_history) + [new_entry]

        polish_count = state.polish_count
        if quality.passed and _has_actionable_warnings(quality.warnings):
            polish_count += 1

        oscillating = False
        if len(full_history) >= 2:
            if set(full_history[-2]["errors"]) == set(full_history[-1]["errors"]) and full_history[-1]["errors"]:
                oscillating = True
                logger.warning("oscillation_detected run_id=%s errors=%s", state.run_id, quality.errors)

        previous_errors = full_history[-2]["errors"] if len(full_history) >= 2 else []

        if agent.settings.fallback_model_enabled:  # type: ignore[attr-defined]
            effective_model = request.model or agent.settings.fallback_model  # type: ignore[attr-defined]
        else:
            effective_model = request.model or agent.settings.model  # type: ignore[attr-defined]

        agent._cost_tracker.set_context(state.run_id, "revise")  # type: ignore[attr-defined]
        revised = agent.revise_bid(  # type: ignore[attr-defined]
            request, analysis, research, draft, quality,
            previous_errors,
            model=effective_model,
        )
        latency_ms = round((time.monotonic() - t0) * 1000)
        logger.info(
            "node=revise done run_id=%s latency_ms=%d revision_count=%d oscillating=%s",
            state.run_id, latency_ms, state.revision_count + 1, oscillating,
        )
        return {
            "draft": revised.model_dump(),
            "revision_count": state.revision_count + 1,
            "revision_history": [new_entry],
            "polish_count": polish_count,
            "oscillating": oscillating,
            "node_timings": {"revise": latency_ms},
        }

    def route_after_quality(state: BidWorkflowState) -> Literal["revise", "__end__"]:
        if state.oscillating:
            logger.warning("route=end (oscillating) run_id=%s", state.run_id)
            return END
        quality = QualityReport.model_validate(state.quality)
        max_revisions = agent.settings.max_revisions  # type: ignore[attr-defined]
        if not quality.passed and state.revision_count < max_revisions:
            return "revise"
        if (
            quality.passed
            and _has_actionable_warnings(quality.warnings)
            and state.polish_count < 1
            and state.revision_count < max_revisions
        ):
            logger.info("route=revise_for_warnings run_id=%s warnings=%s", state.run_id, quality.warnings)
            return "revise"
        return END

    builder = StateGraph(BidWorkflowState)
    builder.add_node("score", score_node)
    builder.add_node("analyze", analyze_node)
    builder.add_node("research", research_node)
    builder.add_node("match", match_node)
    builder.add_node("write", write_node)
    builder.add_node("quality", quality_node)
    builder.add_node("revise", revise_node)

    builder.add_edge(START, "score")
    builder.add_conditional_edges("score", route_after_score, {"analyze": "analyze", END: END})
    builder.add_edge("analyze", "research")
    builder.add_edge("research", "match")
    builder.add_edge("match", "write")
    builder.add_edge("write", "quality")
    builder.add_conditional_edges("quality", route_after_quality, {"revise": "revise", END: END})
    builder.add_edge("revise", "quality")
    return builder


def state_to_response(state) -> GenerateBidResponse:
    # Support both Pydantic model and dict (for backwards compatibility with stream endpoint)
    def _get(key: str, default=None):
        if isinstance(state, dict):
            return state.get(key, default)
        return getattr(state, key, default)

    job_score_data = _get("job_score")
    job_score = JobScore.model_validate(job_score_data) if job_score_data else None
    if _get("skipped"):
        skip_data = _get("job_score") or {}
        skip_reason = skip_data.get("skip_reason") if isinstance(skip_data, dict) else getattr(skip_data, "skip_reason", None)
        return GenerateBidResponse(
            status="skipped",
            skip_reason=skip_reason,
            run_id=_get("run_id"),
            job_score=job_score,
        )
    quality_data = _get("quality")
    quality = QualityReport.model_validate(quality_data)
    if _get("oscillating"):
        quality.warnings.append("Revision loop converged without resolving all errors — manual review required.")
    match_data = _get("match")
    return GenerateBidResponse(
        run_id=_get("run_id"),
        analysis=JobAnalysis.model_validate(_get("analysis")),
        research=ResearchSummary.model_validate(_get("research")),
        bid=BidDraft.model_validate(_get("draft")),
        quality=quality,
        match=ProfileMatch.model_validate(match_data) if match_data else None,
        job_score=job_score,
    )
