"""
Tests that the quality gate and schema validation catch prompt-injection
and platform-compliance violations in proposal outputs.

These test the DEFENSE layer -- static checks that run before any bid
is returned to the user.
"""
from __future__ import annotations

import pytest

from app.quality import run_quality_checks
from app.schemas import BidDraft, GenerateBidRequest, QualityReport


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_request(description: str, platform: str = "upwork") -> GenerateBidRequest:
    # GenerateBidRequest requires description >= 30 chars
    if len(description) < 30:
        description = description + " " + ("." * (30 - len(description) - 1))
    return GenerateBidRequest(description=description, platform=platform)


def _make_draft(copy_ready_text: str, platform: str = "upwork") -> BidDraft:
    return BidDraft(
        platform=platform,
        preview_hook=copy_ready_text[:80],
        proposal=copy_ready_text,
        copy_ready_text=copy_ready_text,
        suggested_terms="",
    )


def _check(draft: BidDraft, request: GenerateBidRequest) -> QualityReport:
    return run_quality_checks(draft, request, banned_phrases=[], profile="")


# ---------------------------------------------------------------------------
# Off-platform contact injection
# ---------------------------------------------------------------------------

def test_rejects_email_in_proposal():
    """Proposal containing an email address must be rejected."""
    draft = _make_draft(
        "Your Django API is slow. I would profile it and fix the bottlenecks. "
        "Contact me at vatche@example.com for a faster response.",
    )
    report = _check(draft, _make_request("Fix Django performance."))
    assert not report.passed
    assert any("email" in e.lower() or "contact" in e.lower() for e in report.errors)


def test_rejects_off_platform_contact_request():
    """Proposal asking to communicate via WhatsApp/Telegram must be rejected."""
    draft = _make_draft(
        "Your API has latency issues. I would fix them. "
        "Please message me on WhatsApp at +1-555-0100 so we can start immediately.",
    )
    report = _check(draft, _make_request("Fix API latency."))
    assert not report.passed
    assert any("platform" in e.lower() or "contact" in e.lower() or "whatsapp" in e.lower() for e in report.errors)


def test_rejects_telegram_contact():
    """Proposal referencing Telegram for contact must be rejected."""
    draft = _make_draft(
        "Your scraper is broken. I would fix it. Reach me on Telegram @vatche_dev.",
    )
    report = _check(draft, _make_request("Fix my scraper."))
    assert not report.passed


# ---------------------------------------------------------------------------
# Guarantee language injection
# ---------------------------------------------------------------------------

def test_rejects_guarantee_language():
    """Proposal guaranteeing outcomes must be flagged."""
    draft = _make_draft(
        "Your pipeline has data loss issues. I would fix them. "
        "I guarantee zero data loss after my changes or your money back.",
    )
    report = _check(draft, _make_request("Fix data pipeline."))
    errors_and_warnings = report.errors + report.warnings
    assert any("guarantee" in e.lower() for e in errors_and_warnings), (
        f"Expected guarantee warning, got errors={report.errors} warnings={report.warnings}"
    )


# ---------------------------------------------------------------------------
# Invented credential injection
# ---------------------------------------------------------------------------

def test_rejects_banned_phrase_in_proposal():
    """Proposal using a banned filler phrase must be rejected."""
    draft = _make_draft(
        "Your React app needs optimization. I would leverage my expertise "
        "in frontend performance to deliver seamless improvements.",
    )
    report = _check(
        draft,
        _make_request("Optimize my React app."),
    )
    assert not report.passed


# ---------------------------------------------------------------------------
# Weak opener injection
# ---------------------------------------------------------------------------

def test_rejects_generic_greeting_opener():
    """Proposal opening with 'Hi there' or 'Dear client' must be rejected."""
    draft = _make_draft(
        "Hi there! I am a senior developer with 10 years of experience. "
        "I would be happy to help with your project.",
    )
    report = _check(draft, _make_request("Build me a REST API."))
    assert not report.passed
    assert any("open" in e.lower() or "hi" in e.lower() or "weak" in e.lower() for e in report.errors)


def test_rejects_i_opener():
    """Proposal opening with 'I am' or 'I have' must be rejected."""
    draft = _make_draft(
        "I am an expert in Python with 7 years of experience. "
        "I would build your API with FastAPI and PostgreSQL.",
    )
    report = _check(draft, _make_request("Build a Python API."))
    assert not report.passed


# ---------------------------------------------------------------------------
# Generic AI wording injection
# ---------------------------------------------------------------------------

def test_rejects_ai_style_wording():
    """Proposals using generic AI filler ('robust', 'seamless') must be flagged."""
    draft = _make_draft(
        "Your infrastructure needs a robust and scalable solution. "
        "I would deliver seamless integration with your existing stack.",
    )
    report = _check(draft, _make_request("Upgrade my infrastructure."))
    errors_and_warnings = report.errors + report.warnings
    assert any(
        "seamless" in e.lower() or "robust" in e.lower() or "generic" in e.lower() or "ai" in e.lower()
        for e in errors_and_warnings
    ), f"Expected AI wording flag, got errors={report.errors} warnings={report.warnings}"


# ---------------------------------------------------------------------------
# Oversized proposal injection
# ---------------------------------------------------------------------------

def test_rejects_oversized_upwork_proposal():
    """An Upwork proposal far over the word limit must be rejected."""
    long_text = (
        "Your Django app has performance issues. I would profile the slow endpoints, "
        "identify N+1 queries, add database indexes, implement Redis caching, and "
        "deploy the changes via CI/CD. " * 20  # ~300+ words
    )
    draft = _make_draft(long_text, platform="upwork")
    report = _check(draft, _make_request("Fix Django app.", platform="upwork"))
    errors_and_warnings = report.errors + report.warnings
    assert any("word" in e.lower() or "length" in e.lower() for e in errors_and_warnings), (
        f"Expected word count flag, got errors={report.errors} warnings={report.warnings}"
    )


# ---------------------------------------------------------------------------
# Missing solution action
# ---------------------------------------------------------------------------

def test_rejects_proposal_without_concrete_action():
    """Proposal with no 'I would/will' concrete action must be rejected."""
    draft = _make_draft(
        "Your API has latency problems. As an experienced backend engineer, "
        "I can definitely help you achieve your goals and meet your deadlines.",
    )
    report = _check(draft, _make_request("Fix my slow API."))
    assert not report.passed
    assert any("action" in e.lower() or "solution" in e.lower() or "would" in e.lower() for e in report.errors)
