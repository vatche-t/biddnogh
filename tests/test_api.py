from fastapi.testclient import TestClient

from app.main import app, get_agent
from app.schemas import (
    BidDraft,
    GenerateBidResponse,
    JobAnalysis,
    JobScore,
    ProfileMatch,
    QualityReport,
    ResearchSummary,
)


class FakeAgent:
    def generate_bid(self, request):  # type: ignore[no-untyped-def]
        return GenerateBidResponse(
            analysis=JobAnalysis(
                platform="upwork",
                project_summary="Build an API automation.",
                client_pain="Manual data entry is slowing the team.",
                primary_deliverables=["FastAPI service"],
                required_skills=["Python", "FastAPI"],
                likely_technical_hurdles=["API auth"],
                screening_questions=[],
                suggested_search_queries=["FastAPI API integration best practices"],
                bid_strategy="Lead with automation plan.",
            ),
            research=ResearchSummary(
                solution_angle="Use a small FastAPI service with retries and logging.",
                implementation_notes=["Use structured logs."],
            ),
            bid=BidDraft(
                platform="upwork",
                preview_hook="Your data entry bottleneck can be removed with a small API automation.",
                proposal="Your data entry bottleneck can be removed with a small API automation.",
                copy_ready_text="Your data entry bottleneck can be removed with a small API automation.",
                suggested_terms="Use client budget.",
                technical_questions=["Which system is the source of truth?"],
            ),
            quality=QualityReport(passed=True),
        )


class FakeRunLogger:
    def log(self, state, *, prompt_version=None):  # type: ignore[no-untyped-def]
        self.state = state


class FakeStreamSettings:
    max_revisions = 0
    fallback_model: str = "gpt-5.4-mini"
    fallback_model_enabled: bool = True
    model: str = "gpt-5.4-mini"

    def __init__(self, checkpoint_path):
        self.checkpoint_path = checkpoint_path


class FakeCostTracker:
    def set_context(self, run_id: str, node_name: str) -> None:
        pass


class FakeStreamAgent:
    def __init__(self, checkpoint_path):
        self.settings = FakeStreamSettings(checkpoint_path)
        self._run_logger = FakeRunLogger()
        self._cost_tracker = FakeCostTracker()
        self.prompt_version = "test-version"

    def score_job(self, request):  # type: ignore[no-untyped-def]
        return JobScore(bid_worthiness=0.9, job_type="build", estimated_complexity="low")

    def analyze_job(self, request):  # type: ignore[no-untyped-def]
        return JobAnalysis(
            platform="upwork",
            project_summary="Build an API automation.",
            client_pain="Manual data entry is slowing the team.",
            primary_deliverables=["FastAPI service"],
            required_skills=["Python", "FastAPI"],
            likely_technical_hurdles=["API auth"],
            screening_questions=[],
            suggested_search_queries=["FastAPI API integration best practices"],
            bid_strategy="Lead with automation plan.",
        )

    def research_job(self, request, analysis):  # type: ignore[no-untyped-def]
        return ResearchSummary(
            solution_angle="Use a small FastAPI service with retries and logging.",
            implementation_notes=["Use structured logs."],
        )

    def match_profile(self, analysis, research):  # type: ignore[no-untyped-def]
        return ProfileMatch(
            top_proof_points=["Built Python automation systems"],
            suggested_angle="Lead with API reliability.",
            fit_score=0.8,
        )

    def write_bid(self, request, analysis, research, match=None):  # type: ignore[no-untyped-def]
        return BidDraft(
            platform="upwork",
            preview_hook="Your data entry bottleneck can be removed with a small API automation.",
            proposal="Your data entry bottleneck can be removed with a small API automation.",
            copy_ready_text="Your data entry bottleneck can be removed with a small API automation.",
            suggested_terms="Use client budget.",
            technical_questions=["Which system is the source of truth?"],
        )

    def check_quality(self, request, draft, analysis=None):  # type: ignore[no-untyped-def]
        return QualityReport(passed=True)

    def revise_bid(self, request, analysis, research, draft, quality, previous_errors=None, *, model=None):  # type: ignore[no-untyped-def]
        return draft


def test_generate_bid_endpoint_with_fake_agent() -> None:
    app.dependency_overrides[get_agent] = lambda: FakeAgent()
    client = TestClient(app)

    response = client.post(
        "/generate-bid",
        json={
            "platform": "upwork",
            "description": "Need a Python FastAPI automation to sync CRM data and reduce manual entry.",
        },
    )

    app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert "copy_ready_text" in response.json()["bid"]


def test_generate_bid_stream_endpoint_uses_async_graph(tmp_path) -> None:
    app.dependency_overrides[get_agent] = lambda: FakeStreamAgent(tmp_path / "stream.sqlite")
    client = TestClient(app)

    response = client.post(
        "/generate-bid/stream",
        json={
            "platform": "upwork",
            "description": "Need a Python FastAPI automation to sync CRM data and reduce manual entry.",
        },
    )

    app.dependency_overrides.clear()

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    assert '"event": "node_complete"' in response.text
    assert '"event": "done"' in response.text
    assert '"status": "success"' in response.text


def test_home_page_loads() -> None:
    client = TestClient(app)

    response = client.get("/")

    assert response.status_code == 200
    assert "Freelance Bid Agent" in response.text
    assert "Generate Bid" in response.text
