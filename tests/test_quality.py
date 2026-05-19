from types import SimpleNamespace

from app.agent import BidAgent
from app.quality import _proof_verifiable, filter_client_screening_questions, run_quality_checks
from app.schemas import BidDraft, GenerateBidRequest, QualityReport


def _draft(text: str) -> BidDraft:
    return BidDraft(
        platform="upwork",
        preview_hook=text.splitlines()[0],
        proposal=text,
        copy_ready_text=text,
        suggested_terms="Use the client's stated budget if it matches scope.",
        technical_questions=["Which API should be the source of truth?"],
    )


def test_quality_rejects_banned_phrases() -> None:
    request = GenerateBidRequest(description="Need a Python automation for syncing CRM records and reporting errors.")
    report = run_quality_checks(_draft("I will delve into your CRM workflow."), request, ["delve"])

    assert not report.passed
    assert "Contains banned phrase: delve" in report.errors


def test_quality_rejects_off_platform_contact() -> None:
    request = GenerateBidRequest(description="Need a Python automation for syncing CRM records and reporting errors.")
    report = run_quality_checks(_draft("I can solve this. Send me your email and I will start."), request, [])

    assert not report.passed
    assert "Contains possible off-platform contact language." in report.errors


def test_quality_allows_email_workflow_language() -> None:
    request = GenerateBidRequest(description="Need an assistant that drafts emails and integrates with Microsoft 365.")
    proposal = (
        "Your email drafting bottleneck sounds like it lives at the template-personalization layer — "
        "a common pain when scaling outreach through Microsoft 365 without breaking IT policies. "
        "I have built two similar email automation systems, one integrating Graph API with a CRM and "
        "another generating personalized drafts from structured data, both in production today. "
        "I would audit your existing email workflows and 365 permissions, design the drafting pipeline with approval gates, "
        "implement via Graph API and Power Automate, "
        "and deliver tested templates with onboarding docs. "
        "A few questions: which email ecosystem are you standardizing on — Exchange Online or hybrid? "
        "Does the solution need to stay within Microsoft's compliance boundary? "
        "Happy to walk through a quick architecture call to validate scope before you commit."
    )
    report = run_quality_checks(_draft(proposal), request, [])

    assert report.passed
    assert not any("off-platform" in e.lower() or "email" in e.lower() for e in report.errors)


_PROOF_PROPOSAL = (
    "Your RAG pipeline bottleneck is a retrieval quality issue, not just infrastructure. "
    "I built an enterprise RAG pipeline serving over fifty thousand users in production, "
    "reducing hallucination rate by forty percent through hybrid search and reranking. "
    "I would audit the current chunking strategy, build an evaluation harness "
    "with your domain questions, implement hybrid BM25 plus dense retrieval, and iterate "
    "on reranking until precision meets your threshold. This covers embeddings, indexing, "
    "and the retrieval-augmented generation loop end to end with documented handoff. "
    "Questions: do you have sample failed queries to use as a benchmark? "
    "What embedding model are you currently using or evaluating? "
    "Happy to walk through the architecture in a short call."
)


def _draft_with_proof(text: str, proof_used: list[str]) -> BidDraft:
    return BidDraft(
        platform="general",
        preview_hook=text.splitlines()[0],
        proposal=text,
        copy_ready_text=text,
        suggested_terms="TBD after discovery.",
        technical_questions=["What embedding model are you using?"],
        profile_proof_used=proof_used,
    )


def test_quality_rejects_weak_preview_opening() -> None:
    request = GenerateBidRequest(description="Need a reliable RAG assistant over private company documents.")
    report = run_quality_checks(_draft("Hi Ayoub,\nI can build this RAG assistant."), request, [])

    assert not report.passed
    assert "Opening line wastes the proposal preview." in report.errors


# D2 — profile proof cross-reference

def test_proof_verifiable_passes_when_keywords_in_profile() -> None:
    profile = "Built enterprise RAG pipeline serving 50k users in production."
    assert _proof_verifiable("Built enterprise RAG pipeline serving 50k users", profile) is True


def test_proof_verifiable_fails_when_keywords_absent_from_profile() -> None:
    profile = "I am a React and Node developer specialising in frontend dashboards."
    assert _proof_verifiable("Built enterprise RAG pipeline serving 50k users", profile) is False


def test_proof_verifiable_passes_for_empty_or_trivial_point() -> None:
    assert _proof_verifiable("", "any profile text") is True
    assert _proof_verifiable("and the", "any profile text") is True  # all words <= 4 chars or stop words


def test_run_quality_checks_flags_unverifiable_proof() -> None:
    request = GenerateBidRequest(description="Build a RAG system for internal docs.")
    profile = "I am a web developer with React and Node experience."
    draft = _draft_with_proof(_PROOF_PROPOSAL, proof_used=["Built enterprise RAG pipeline serving 50k users"])
    report = run_quality_checks(draft, request, [], profile=profile)

    assert not report.passed
    assert any("Cited proof point not verifiable" in e for e in report.errors)


def test_quality_rejects_markdown_section_template() -> None:
    request = GenerateBidRequest(description="Need Django and JavaScript help scaling our web application.")
    proposal = (
        "Your Django app needs a tighter path for performance before it can scale reliably.\n\n"
        "**Approach:**\n"
        "1. Audit slow queries.\n"
        "2. Add Redis caching.\n"
        "**Technical Question:** What timeline do you expect?"
    )
    report = run_quality_checks(_draft(proposal), request, [])

    assert not report.passed
    assert any("AI-template formatting" in e for e in report.errors)


def test_quality_rejects_generic_ai_style_wording() -> None:
    request = GenerateBidRequest(description="Need Django and JavaScript help scaling our web application.")
    proposal = (
        "Ensure robust scalability and performance for your web applications. "
        "I leverage my expertise in Python and Django to deliver tailored solutions that are aligned with your growth initiatives. "
        "What are the timelines and expectations for the CTO transition?"
    )
    report = run_quality_checks(_draft(proposal), request, [])

    assert not report.passed
    assert any("Generic AI" in e for e in report.errors)


def test_quality_rejects_hook_that_ignores_job_specific_technology() -> None:
    request = GenerateBidRequest(description="Need Django and JavaScript help scaling our web application.")
    proposal = (
        "Your web application likely has performance bottlenecks that need a careful backend review. "
        "I'm Vatche, a Senior AI Engineer with production API and data-system experience. "
        "I would inspect the slow paths, review database behavior, and tighten the API/frontend boundary before expanding scope. "
        "Which performance metric is hurting most right now?"
    )
    report = run_quality_checks(_draft(proposal), request, [])

    assert not report.passed
    assert any("Hook is too generic" in e for e in report.errors)


def test_quality_accepts_tabular_ml_turnover_hook_with_domain_terms() -> None:
    request = GenerateBidRequest(
        description=(
            "Validating an employee turnover classification model with 30, 60, and 90-day windows. "
            "Need XGBoost, LightGBM, CatBoost, survival analysis, SHAP, Python, pandas, scikit-learn, and SQL."
        )
    )
    proposal = (
        "Your turnover model's 30/60/90-day temporal backtest needs leakage-free validation before the probabilities are trustworthy. "
        "I focus on production tabular ML with clean evaluation, calibration, and explainability. "
        "I would build as-of feature snapshots, run rolling temporal folds with an embargo gap, score each horizon for calibration and discrimination, "
        "produce fold-matched SHAP summaries, and compare logistic regression, XGBoost, LightGBM, CatBoost, and a Cox PH survival baseline on the same cutoffs. "
        "How are you defining the labels for employees still active at cutoff?"
    )
    report = run_quality_checks(_draft(proposal), request, [])

    assert report.passed


def test_quality_ignores_synthetic_screening_questions_without_client_questions() -> None:
    description = (
        "Validating an employee turnover classification model with 30, 60, and 90-day windows. "
        "Need XGBoost, LightGBM, CatBoost, survival analysis, SHAP, Python, pandas, scikit-learn, and SQL."
    )
    request = GenerateBidRequest(description=description)
    proposal = (
        "Your turnover model's 30/60/90-day temporal backtest needs leakage-free validation before the probabilities are trustworthy. "
        "I focus on production tabular ML with clean evaluation, calibration, and explainability. "
        "I would build as-of feature snapshots, run rolling temporal folds with an embargo gap, score each horizon for calibration and discrimination, "
        "produce fold-matched SHAP summaries, and compare logistic regression, XGBoost, LightGBM, CatBoost, and a Cox PH survival baseline on the same cutoffs. "
        "How are you defining the labels for employees still active at cutoff?"
    )
    report = run_quality_checks(
        _draft(proposal),
        request,
        [],
        screening_questions=["Target setup", "Data readiness", "Metrics", "Censoring"],
    )

    assert report.passed
    assert filter_client_screening_questions(description, ["Target setup", "Data readiness"]) == []


def test_quality_rejects_bid_without_concrete_solution_action() -> None:
    request = GenerateBidRequest(description="Need Django and JavaScript help scaling our web application.")
    proposal = (
        "Your Django and JavaScript app needs a cleaner performance path before the CTO role expands. "
        "I'm Vatche, a Senior AI Engineer who has worked on production APIs and data systems. "
        "My background is a strong fit for backend stability and API work. "
        "Which performance metric is hurting most right now?"
    )
    report = run_quality_checks(_draft(proposal), request, [])

    assert not report.passed
    assert any("Missing concrete solution action" in e for e in report.errors)


_EDGESTACK_DESCRIPTION = """
Please address all three.
1. Persistence & multi-device sync architecture. Today watchlist, holdings, trade log, and user preferences live in browser localStorage. Would you push the localStorage data to dedicated Postgres tables behind new REST endpoints, or use a more event-sourced approach?
2. Broker integration & regulatory boundaries. What does production-grade order routing look like — idempotency keys, partial fills, websocket reconnect, paper-vs-live toggling? How do you handle SEC/FINRA gray zone and disclaimers?
3. Monetization & growth-readiness. I need Stripe billing, AI token usage metering, trial flow, analytics, Sentry, and unit economics for Polygon + Anthropic costs.
"""


def test_quality_rejects_edgestack_bid_that_does_not_answer_all_three() -> None:
    request = GenerateBidRequest(description=_EDGESTACK_DESCRIPTION)
    proposal = (
        "Your EdgeStack prototype needs a path from local workstation to SaaS. "
        "I'm Vatche, a Senior AI Engineer focused on backend systems. "
        "I would migrate localStorage to Postgres behind REST endpoints and add broker APIs later. "
        "Which regulatory concerns are highest priority?"
    )
    report = run_quality_checks(_draft(proposal), request, [])

    assert not report.passed
    assert any("persistence" in e.lower() for e in report.errors)
    assert any("broker" in e.lower() for e in report.errors)
    assert any("monetization" in e.lower() for e in report.errors)


def test_quality_rejects_edgestack_bid_that_compresses_three_answers_into_one_paragraph() -> None:
    request = GenerateBidRequest(description=_EDGESTACK_DESCRIPTION)
    proposal = (
        "Your EdgeStack trading workstation needs a path from prototype to SaaS. "
        "I'm Vatche, a Senior AI Engineer focused on backend and data systems. "
        "I would move localStorage to PostgreSQL behind REST endpoints with a versioned migration and audit trail, "
        "then design broker order routing around idempotency keys, partial fills, websocket reconnects, paper/live separation, "
        "and SEC/FINRA-aware disclaimer UX. I would ship Stripe billing, subscription plans, PostHog analytics, Sentry, "
        "AI token usage metering, and a unit economics model for Polygon and Anthropic costs. "
        "Which risk should we de-risk first?"
    )
    report = run_quality_checks(_draft(proposal), request, [])

    assert not report.passed
    assert any("numbered" in e.lower() or "three visible answers" in e.lower() for e in report.errors)


def test_quality_rejects_unsupported_fintech_claims_when_profile_lacks_them() -> None:
    request = GenerateBidRequest(description=_EDGESTACK_DESCRIPTION)
    proposal = (
        "Your localStorage-based trading prototype already has the hard workflow; the next step is turning browser-state behavior into a product-grade SaaS path.\n"
        "1. Persistence: I would start with dedicated Postgres tables behind REST endpoints for watchlist, holdings, trade log, and preferences, then run a versioned localStorage import so the current single-user flow keeps working. I would keep an append-only audit trail for compliance-sensitive changes instead of making the whole system event-sourced from day one.\n"
        "2. Broker/regulatory: I would design broker order routing around idempotency keys, paper/live separation, partial-fill state, websocket reconnect handling, and manual confirmation boundaries. I have successfully handled this before in fintech projects with SEC/FINRA expectations.\n"
        "3. Monetization: I would ship Stripe subscriptions first, then PostHog retention analytics and Sentry, then Claude/Polygon usage metering and a unit-economics model for $20-50 plans. Which part is the bigger risk today: sync correctness, broker liability, or data/LLM margin?"
    )
    report = run_quality_checks(_draft(proposal), request, [], profile="Python, FastAPI, e-commerce data systems")

    assert not report.passed
    assert any("unsupported fintech" in e.lower() for e in report.errors)


def test_quality_accepts_edgestack_bid_that_answers_all_three() -> None:
    request = GenerateBidRequest(description=_EDGESTACK_DESCRIPTION)
    proposal = (
        "Your localStorage-based trading prototype already has the hard workflow; the next step is turning browser-state behavior into a product-grade SaaS path.\n"
        "1. Persistence: I would start with dedicated Postgres tables behind REST endpoints for watchlist, holdings, trade log, and preferences, then run a versioned localStorage import so the current single-user flow keeps working. I would keep an append-only audit trail for compliance-sensitive changes instead of making the whole system event-sourced from day one.\n"
        "2. Broker/regulatory: I would design broker order routing around idempotency keys, paper/live separation, partial-fill state, websocket reconnect handling, and manual confirmation boundaries. I have not worked as SEC/FINRA counsel, so I would keep signals framed as user-directed tooling with clear disclaimers and compliance review before direct trading.\n"
        "3. Monetization: I would ship Stripe subscriptions first, then PostHog retention analytics and Sentry, then Claude/Polygon usage metering and a unit-economics model for $20-50 plans. Which part is the bigger risk today: sync correctness, broker liability, or data/LLM margin?"
    )
    report = run_quality_checks(_draft(proposal), request, [])

    assert report.passed


def test_run_quality_checks_passes_verifiable_proof() -> None:
    request = GenerateBidRequest(description="Build a RAG system for internal docs.")
    profile = "Built enterprise RAG pipeline serving 50k users with hybrid search and reranking."
    draft = _draft_with_proof(_PROOF_PROPOSAL, proof_used=["Built enterprise RAG pipeline serving 50k users"])
    report = run_quality_checks(draft, request, [], profile=profile)

    assert report.passed
    assert not any("Cited proof point not verifiable" in e for e in report.errors)


def test_run_quality_checks_skips_proof_check_when_profile_empty() -> None:
    request = GenerateBidRequest(description="Build a RAG system for internal docs.")
    draft = _draft_with_proof(_PROOF_PROPOSAL, proof_used=["Built enterprise RAG pipeline serving 50k users"])
    report = run_quality_checks(draft, request, [], profile="")

    assert not any("Cited proof point not verifiable" in e for e in report.errors)


def test_llm_quality_errors_are_advisory_when_static_checks_pass() -> None:
    class FakeAgent:
        settings = SimpleNamespace(model="fake-model")
        context = SimpleNamespace(profile="", bid_rules="", banned_phrases=[])

        def _parse_response(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            return QualityReport(
                passed=False,
                errors=["Length: The copy_ready_text is 174 words."],
                warnings=["Tone could be more specific."],
                score=0.6,
                revision_guidance="Rewrite shorter.",
            )

    proposal = (
        "Your Django application needs targeted backend profiling before the Fractional CTO conversation makes sense. "
        "I'm Vatche, a Senior AI Engineer who has built production data and AI systems where backend stability, APIs, "
        "and measurable performance mattered. I would first inspect the slow paths in Django, review query behavior and "
        "API boundaries, then tighten caching, database access, and frontend integration around the parts causing real user "
        "friction. That gives you a cleaner technical base before deciding whether the role should expand into CTO-level "
        "ownership. Which performance metric is hurting most right now: response time, error rate, database load, or release speed?"
    )
    request = GenerateBidRequest(description="Need Django and JavaScript help scaling our web application.")
    report = BidAgent.check_quality(FakeAgent(), request, _draft(proposal))

    assert report.passed
    assert report.errors == []
    assert "Reviewer note: Length" in report.warnings[0]
