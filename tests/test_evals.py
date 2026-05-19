"""
Eval harness for proposal quality regression testing.

Usage:
    # Run static evals only (fast, no LLM cost):
    pytest tests/test_evals.py -v

    # Run LLM-as-judge scoring (costs ~$0.01, needs OPENAI_API_KEY):
    pytest tests/test_evals.py -v --llm-judge

Add your winning proposals to tests/eval/golden_set.json to grow the eval set.
Track prompt_version in test output to correlate quality changes with prompt changes.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.config import Settings
from app.profile import load_agent_context
from app.quality import run_quality_checks
from app.schemas import BidDraft, GenerateBidRequest, QualityReport

GOLDEN_SET_PATH = Path(__file__).parent / "eval" / "golden_set.json"
MIN_QUALITY_SCORE = 0.60  # proposals scoring below this are regressions
EVAL_CONTEXT = load_agent_context(Settings())


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_golden_set() -> list[dict]:
    if not GOLDEN_SET_PATH.exists():
        return []
    data = json.loads(GOLDEN_SET_PATH.read_text())
    return data.get("examples", [])


def _make_draft(proposal: str, platform: str, proof_used: list[str] | None = None) -> BidDraft:
    return BidDraft(
        platform=platform,
        preview_hook=proposal[:120],
        proposal=proposal,
        copy_ready_text=proposal,
        suggested_terms="",
        profile_proof_used=proof_used or [],
    )


def _make_request(job_post: str, platform: str) -> GenerateBidRequest:
    return GenerateBidRequest(description=job_post, platform=platform)


def _static_score(draft: BidDraft, request: GenerateBidRequest) -> QualityReport:
    return run_quality_checks(
        draft,
        request,
        banned_phrases=EVAL_CONTEXT.banned_phrases,
        profile=EVAL_CONTEXT.profile,
    )


# ---------------------------------------------------------------------------
# Static eval tests (always run)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("example", load_golden_set(), ids=lambda e: e["id"])
def test_golden_proposal_passes_static_quality(example: dict):
    """Every golden proposal must pass all static quality checks."""
    proposal = example["ideal_proposal"]
    platform = example.get("platform", "upwork")
    job_post = example["job_post"]

    draft = _make_draft(proposal, platform, example.get("profile_proof_used"))
    request = _make_request(job_post, platform)
    report = _static_score(draft, request)

    assert report.passed, (
        f"Golden example {example['id']} failed static quality checks.\n"
        f"Errors: {report.errors}\n"
        f"Warnings: {report.warnings}\n"
        f"This means the golden proposal violates a quality rule — fix the golden set entry."
    )


@pytest.mark.parametrize("example", load_golden_set(), ids=lambda e: e["id"])
def test_golden_proposal_static_score_above_threshold(example: dict):
    """Every golden proposal must score above MIN_QUALITY_SCORE on static checks."""
    draft = _make_draft(
        example["ideal_proposal"],
        example.get("platform", "upwork"),
        example.get("profile_proof_used"),
    )
    request = _make_request(example["job_post"], example.get("platform", "upwork"))
    report = _static_score(draft, request)

    assert report.score >= MIN_QUALITY_SCORE or report.passed, (
        f"Golden example {example['id']} score {report.score:.2f} below threshold {MIN_QUALITY_SCORE}.\n"
        f"Errors: {report.errors}"
    )


# ---------------------------------------------------------------------------
# LLM-as-judge tests (opt-in, cost money)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("example", load_golden_set(), ids=lambda e: e["id"])
def test_llm_judge_scores_golden_proposal(example: dict, request: pytest.FixtureRequest):
    """LLM-as-judge scoring — only runs with --llm-judge flag."""
    if not request.config.getoption("--llm-judge"):
        pytest.skip("LLM judge disabled — run with --llm-judge to enable")

    if not os.environ.get("OPENAI_API_KEY"):
        pytest.skip("OPENAI_API_KEY not set")

    from openai import OpenAI
    client = OpenAI()

    rubric = """Score this freelance proposal on each criterion from 1-5.
Return JSON: {"hook": int, "proof": int, "solution": int, "cta": int, "overall": int, "verdict": "pass"|"fail"}
Pass threshold: overall >= 4."""

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": rubric},
            {"role": "user", "content": f"Job post:\n{example['job_post']}\n\nProposal:\n{example['ideal_proposal']}"},
        ],
        max_tokens=200,
    )
    scores = json.loads(response.choices[0].message.content)

    human = example.get("human_scores", {})
    print(f"\n{example['id']}: LLM scores={scores} | Human={human}")

    assert scores.get("verdict") == "pass", (
        f"LLM judge rated {example['id']} as fail: {scores}"
    )
    assert scores.get("overall", 0) >= 4, (
        f"LLM judge overall score {scores.get('overall')} < 4 for {example['id']}"
    )
