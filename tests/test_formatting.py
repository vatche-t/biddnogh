from app.formatting import clean_proposal_text, normalize_bid_draft, strengthen_direct_answer_draft
from app.schemas import BidDraft


def test_clean_proposal_text_removes_markdown_sections_and_lists() -> None:
    text = """
Your Django app needs a cleaner backend path before it can scale.

**Approach:**
1. Audit slow queries.
2. Add Redis caching.

**Technical Question:**
- Which metric hurts most right now?
"""

    assert clean_proposal_text(text) == (
        "Your Django app needs a cleaner backend path before it can scale. "
        "Audit slow queries. Add Redis caching. Which metric hurts most right now?"
    )


def test_normalize_bid_draft_cleans_all_display_fields() -> None:
    draft = BidDraft(
        platform="upwork",
        preview_hook="**Solution:** Your Django app is slow.",
        proposal="**Approach:**\n1. Profile Django.\n2. Tighten APIs.",
        copy_ready_text="**Approach:**\n1. Profile Django.\n2. Tighten APIs.",
        suggested_terms="TBD",
    )

    normalized = normalize_bid_draft(draft)

    assert normalized.preview_hook == "Your Django app is slow."
    assert normalized.proposal == "Profile Django. Tighten APIs."
    assert normalized.copy_ready_text == "Profile Django. Tighten APIs."


def test_clean_proposal_text_replaces_generic_style_phrases() -> None:
    text = (
        "I'm Vatche, skilled in backend systems. I would start with a performance audit for enhanced scalability. "
        "Stripe metering is crucial when transforming prototypes into scalable systems."
    )

    assert clean_proposal_text(text) == (
        "I'm Vatche, focused on backend systems. I would start with a performance audit for cleaner scaling. "
        "Stripe metering is important when moving prototypes toward production systems."
    )


def test_clean_proposal_text_preserves_numbered_direct_answers() -> None:
    text = """
**Approach:**
1. Persistence: I would migrate localStorage to Postgres.
2. Broker/regulatory: I would use idempotency keys.
3. Monetization: I would start with Stripe billing.
"""

    assert clean_proposal_text(text) == (
        "1. Persistence: I would migrate localStorage to Postgres.\n"
        "2. Broker/regulatory: I would use idempotency keys.\n"
        "3. Monetization: I would start with Stripe billing."
    )


def test_clean_proposal_text_splits_inline_numbered_direct_answers() -> None:
    text = (
        "Move EdgeStack toward SaaS. 1. Persistence: I would migrate localStorage to Postgres. "
        "2. Broker/regulatory: I would use idempotency keys. "
        "3. Monetization: I would start with Stripe billing."
    )

    assert clean_proposal_text(text) == (
        "Move EdgeStack toward SaaS.\n"
        "1. Persistence: I would migrate localStorage to Postgres.\n"
        "2. Broker/regulatory: I would use idempotency keys.\n"
        "3. Monetization: I would start with Stripe billing."
    )


def test_strengthen_direct_answer_draft_uses_model_screening_answers_not_fixed_text() -> None:
    description = (
        "Please address all three.\n"
        "1. Persistence: localStorage to Postgres REST endpoints for multi-device sync.\n"
        "2. Broker integration: idempotency keys, partial fills, websocket reconnect, SEC/FINRA disclaimers.\n"
        "3. Monetization: Stripe billing, usage metering, PostHog, Sentry, Polygon and Anthropic costs."
    )
    draft = BidDraft(
        platform="upwork",
        preview_hook="Take your prototype to SaaS.",
        proposal="Take your prototype to SaaS.",
        copy_ready_text=(
            "Take your prototype to a shippable SaaS. I would migrate localStorage, add broker APIs, "
            "and use Stripe billing. Which broker matters first?"
        ),
        screening_answers=[
            {
                "question": "Persistence & multi-device sync architecture",
                "answer": "I would migrate localStorage data to Postgres REST endpoints with a versioned import and audit rows.",
            },
            {
                "question": "Broker integration & regulatory boundaries",
                "answer": "I would design broker routing with idempotency keys, partial-fill state, websocket reconnects, and paper/live separation.",
            },
            {
                "question": "Monetization & growth-readiness",
                "answer": "I would implement Stripe plans, usage metering, retention analytics, Sentry, and a unit-economics model.",
            },
        ],
        suggested_terms="TBD",
    )

    strengthened = strengthen_direct_answer_draft(
        draft,
        description,
        [
            "Persistence & multi-device sync architecture",
            "Broker integration & regulatory boundaries",
            "Monetization & growth-readiness",
        ],
    )

    assert "1. Persistence:" in strengthened.copy_ready_text
    assert "2. Broker/regulatory:" in strengthened.copy_ready_text
    assert "3. Monetization:" in strengthened.copy_ready_text
    assert "I would migrate localStorage data to Postgres REST endpoints" in strengthened.copy_ready_text
    assert "SEC/FINRA legal experience" not in strengthened.copy_ready_text
