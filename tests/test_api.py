from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app, get_agent, get_outcome_tracker
from app.schemas import (
    BidDraft,
    GenerateBidResponse,
    JobAnalysis,
    JobScore,
    ProfileMatch,
    QualityReport,
    ResearchSummary,
)


class FakeRAG:
    def __init__(self) -> None:
        self.stored: list[dict] = []
        self.updated: list[tuple[str, str]] = []

    def store(self, **kwargs):  # type: ignore[no-untyped-def]
        self.stored.append(kwargs)

    def update_outcome(self, run_id: str, outcome: str) -> None:
        self.updated.append((run_id, outcome))


class FakeAgent:
    def __init__(self) -> None:
        self.rag = FakeRAG()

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
        self.rag = FakeRAG()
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


class FakeOutcomeTracker:
    def __init__(self) -> None:
        self.upserts: list[tuple[str, str, str | None]] = []

    def upsert(self, run_id: str, status: str, notes: str | None = None) -> dict:
        self.upserts.append((run_id, status, notes))
        return {
            "run_id": run_id,
            "status": status,
            "notes": notes,
            "recorded_at": "2026-05-19T00:00:00+00:00",
            "updated_at": "2026-05-19T00:00:00+00:00",
        }


class FakeCritiqueAgent:
    context = SimpleNamespace(banned_phrases=[], profile="")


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
    fake = FakeStreamAgent(tmp_path / "stream.sqlite")
    app.dependency_overrides[get_agent] = lambda: fake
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
    assert fake.rag.stored == [
        {
            "run_id": fake.rag.stored[0]["run_id"],
            "job_text": "Need a Python FastAPI automation to sync CRM data and reduce manual entry.",
            "proposal": "Your data entry bottleneck can be removed with a small API automation.",
            "platform": "upwork",
        }
    ]


def test_bid_outcome_updates_rag_store() -> None:
    fake_agent = FakeAgent()
    fake_tracker = FakeOutcomeTracker()
    app.dependency_overrides[get_agent] = lambda: fake_agent
    app.dependency_overrides[get_outcome_tracker] = lambda: fake_tracker
    client = TestClient(app)

    response = client.post(
        "/bids/run-123/outcome",
        json={"status": "responded", "notes": "Client replied."},
    )

    app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["status"] == "responded"
    assert fake_tracker.upserts == [("run-123", "responded", "Client replied.")]
    assert fake_agent.rag.updated == [("run-123", "responded")]


def test_re_critique_reports_nonzero_score_when_static_checks_pass() -> None:
    app.dependency_overrides[get_agent] = lambda: FakeCritiqueAgent()
    client = TestClient(app)

    response = client.post(
        "/re-critique",
        json={
            "platform": "upwork",
            "description": "Need a Python FastAPI automation to sync CRM data and reduce manual entry.",
            "text": (
                "Your Python CRM sync can be removed with a focused FastAPI service that keeps both systems aligned. "
                "I would start by mapping the source fields and failure cases, then build typed REST endpoints, add retry "
                "handling for API errors, and log each sync attempt so your team can see what changed. I have built "
                "Python/FastAPI APIs and data pipelines for production workflows, so I would keep this small, testable, "
                "and easy to hand over. Which CRM fields are most important to sync first?"
            ),
        },
    )

    app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["passed"] is True
    assert response.json()["score"] == 1.0


def test_home_page_loads() -> None:
    client = TestClient(app)

    response = client.get("/")

    assert response.status_code == 200
    assert "Freelance Bid Agent" in response.text
    assert "Generate Bid" in response.text
