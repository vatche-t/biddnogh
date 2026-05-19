from langgraph.checkpoint.memory import InMemorySaver

from app.schemas import (
    BidDraft,
    GenerateBidRequest,
    JobAnalysis,
    JobScore,
    ProfileMatch,
    QualityReport,
    ResearchSummary,
)
from app.workflow import build_bid_workflow, state_to_response


class FakeSettings:
    max_revisions = 1
    fallback_model: str = "gpt-5.4-mini"
    fallback_model_enabled: bool = True


class FakeCostTracker:
    def set_context(self, run_id: str, node_name: str) -> None:
        pass


class FakeGraphAgent:
    settings = FakeSettings()
    _cost_tracker = FakeCostTracker()

    def score_job(self, request: GenerateBidRequest) -> JobScore:
        return JobScore(bid_worthiness=0.9, job_type="build", estimated_complexity="medium")

    def analyze_job(self, request: GenerateBidRequest) -> JobAnalysis:
        return JobAnalysis(
            platform="upwork",
            project_summary="Build a reliable RAG assistant.",
            client_pain="The client needs accurate retrieval over private docs.",
            primary_deliverables=["RAG pipeline"],
            required_skills=["Python", "RAG"],
            likely_technical_hurdles=["retrieval quality"],
            suggested_search_queries=["RAG evaluation best practices"],
            bid_strategy="Lead with retrieval quality and evaluation.",
        )

    def research_job(self, request: GenerateBidRequest, analysis: JobAnalysis) -> ResearchSummary:
        return ResearchSummary(
            searched_queries=analysis.suggested_search_queries,
            solution_angle="Use chunking, reranking, and evals.",
            implementation_notes=["Create retrieval eval set."],
        )

    def match_profile(self, analysis: JobAnalysis, research: ResearchSummary) -> ProfileMatch:
        return ProfileMatch(
            top_proof_points=["Built RAG system for 10K+ docs"],
            suggested_angle="Lead with retrieval quality and eval methodology.",
            fit_score=0.9,
        )

    def write_bid(
        self,
        request: GenerateBidRequest,
        analysis: JobAnalysis,
        research: ResearchSummary,
        match: ProfileMatch | None = None,
    ) -> BidDraft:
        return BidDraft(
            platform="upwork",
            preview_hook="Your RAG issue is really a retrieval-quality problem.",
            proposal="Your RAG issue is really a retrieval-quality problem.",
            copy_ready_text="Your RAG issue is really a retrieval-quality problem.",
            suggested_terms="Start with a fixed discovery milestone.",
            technical_questions=["Do you already have sample failed questions?"],
        )

    def check_quality(
        self, request: GenerateBidRequest, draft: BidDraft, analysis: JobAnalysis | None = None
    ) -> QualityReport:
        return QualityReport(passed=True)

    def revise_bid(
        self,
        request: GenerateBidRequest,
        analysis: JobAnalysis,
        research: ResearchSummary,
        draft: BidDraft,
        quality: QualityReport,
        previous_errors: list[str] | None = None,
        *,
        model: str | None = None,
    ) -> BidDraft:
        return draft


class FakeSkipAgent(FakeGraphAgent):
    """Agent whose score_job returns bid_worthiness below the skip threshold."""

    def score_job(self, request: GenerateBidRequest) -> JobScore:
        return JobScore(
            bid_worthiness=0.1,
            skip_reason="Job post is too vague with no stated budget.",
            job_type="unknown",
            estimated_complexity="low",
        )


class FakeOscillatingAgent(FakeGraphAgent):
    """Agent whose check_quality always fails with the same error, triggering oscillation."""

    class _Settings:
        max_revisions = 3  # Must be >= 2 so two revise calls can happen
        fallback_model: str = "gpt-5.4-mini"
        fallback_model_enabled: bool = True

    settings = _Settings()

    def check_quality(
        self, request: GenerateBidRequest, draft: BidDraft, analysis: JobAnalysis | None = None
    ) -> QualityReport:
        return QualityReport(passed=False, errors=["Hook is generic."])


class FakeWarningPolishAgent(FakeGraphAgent):
    class _Settings:
        max_revisions = 2
        fallback_model: str = "gpt-5.4-mini"
        fallback_model_enabled: bool = True

    settings = _Settings()

    def __init__(self) -> None:
        self.revise_calls = 0
        self._cost_tracker = FakeCostTracker()

    def check_quality(
        self, request: GenerateBidRequest, draft: BidDraft, analysis: JobAnalysis | None = None
    ) -> QualityReport:
        if self.revise_calls == 0:
            return QualityReport(
                passed=True,
                warnings=[
                    "Reviewer note: Proof should cite a more specific profile example.",
                    "Call to Action: Make the question more specific.",
                ],
            )
        return QualityReport(passed=True)

    def revise_bid(
        self,
        request: GenerateBidRequest,
        analysis: JobAnalysis,
        research: ResearchSummary,
        draft: BidDraft,
        quality: QualityReport,
        previous_errors: list[str] | None = None,
        *,
        model: str | None = None,
    ) -> BidDraft:
        self.revise_calls += 1
        return BidDraft(
            platform=draft.platform,
            preview_hook=draft.preview_hook,
            proposal=draft.proposal + " Polished.",
            copy_ready_text=draft.copy_ready_text + " Polished.",
            suggested_terms=draft.suggested_terms,
            technical_questions=["Which failed queries should define the eval set?"],
        )


def _invoke(agent: object, thread_id: str, description: str = "Need a reliable RAG assistant over private company documents.") -> dict:
    graph = build_bid_workflow(agent).compile(checkpointer=InMemorySaver())
    return graph.invoke(
        {"request": {"description": description, "platform": "upwork"}, "run_id": thread_id, "revision_count": 0},
        {"configurable": {"thread_id": thread_id}},
        durability="sync",
    )


def test_bid_workflow_happy_path() -> None:
    state = _invoke(FakeGraphAgent(), "test-run")
    response = state_to_response(state)

    assert response.analysis.client_pain == "The client needs accurate retrieval over private docs."
    assert response.research.solution_angle == "Use chunking, reranking, and evals."
    assert response.quality.passed


# B1 — score_node skip path
def test_score_node_skips_low_worthiness_job() -> None:
    state = _invoke(FakeSkipAgent(), "skip-test", description="Need someone to help me with something vague.")

    assert state.get("skipped") is True
    assert state.get("analysis") is None

    response = state_to_response(state)
    assert response.status == "skipped"
    assert response.skip_reason == "Job post is too vague with no stated budget."
    assert response.analysis is None
    assert response.bid is None
    assert response.job_score is not None
    assert response.job_score.bid_worthiness == 0.1


# B2 — oscillation detection in revision loop
def test_revision_loop_detects_oscillation() -> None:
    state = _invoke(FakeOscillatingAgent(), "oscillation-test")

    assert state.get("oscillating") is True

    response = state_to_response(state)
    assert any("Revision loop" in w for w in response.quality.warnings)
    assert response.status == "success"  # Still returns a result, just with warning


# B3 — match_node populates state and response
def test_match_node_populates_state_and_response() -> None:
    state = _invoke(FakeGraphAgent(), "match-test")

    assert state.get("match") is not None
    match_dict = state["match"]
    assert "top_proof_points" in match_dict
    assert len(match_dict["top_proof_points"]) > 0

    response = state_to_response(state)
    assert response.match is not None
    assert response.match.fit_score == 0.9
    assert "Built RAG system for 10K+ docs" in response.match.top_proof_points


def test_passed_quality_with_actionable_warnings_gets_one_polish_revision() -> None:
    agent = FakeWarningPolishAgent()
    state = _invoke(agent, "warning-polish-test")
    response = state_to_response(state)

    assert agent.revise_calls == 1
    assert state.get("polish_count") == 1
    assert state.get("revision_count") == 1
    assert response.quality.passed
    assert response.quality.warnings == []
    assert response.bid is not None
    assert response.bid.copy_ready_text.endswith("Polished.")
