from __future__ import annotations

from types import SimpleNamespace

import httpx
from openai import BadRequestError

from app.agent import BidAgent
from app.schemas import GenerateBidRequest, JobAnalysis, ResearchSummary


def test_research_job_uses_current_web_search_tool() -> None:
    agent = object.__new__(BidAgent)
    agent.settings = SimpleNamespace(
        disable_web_search=False,
        max_research_tool_calls=3,
        research_model="gpt-5.5",
    )
    captured: dict = {}

    def fake_parse_response(**kwargs):  # type: ignore[no-untyped-def]
        captured.update(kwargs)
        return ResearchSummary(solution_angle="Use a small FastAPI service.")

    agent._parse_response = fake_parse_response  # type: ignore[method-assign]

    request = GenerateBidRequest(
        platform="upwork",
        description="Need a Python FastAPI automation to sync CRM data and reduce manual entry.",
    )
    analysis = JobAnalysis(
        platform="upwork",
        project_summary="Build an API automation.",
        client_pain="Manual data entry slows the team.",
        bid_strategy="Lead with API reliability.",
    )

    result = agent.research_job(request, analysis)

    assert result.solution_angle == "Use a small FastAPI service."
    assert captured["tools"] == [{"type": "web_search", "search_context_size": "medium"}]
    assert captured["max_tool_calls"] == 3


def test_analyze_job_filters_non_client_screening_questions() -> None:
    agent = object.__new__(BidAgent)
    agent.settings = SimpleNamespace(model="gpt-5.5")

    def fake_parse_response(**kwargs):  # type: ignore[no-untyped-def]
        return JobAnalysis(
            platform="upwork",
            project_summary="Validate employee turnover model.",
            client_pain="Needs leakage-free temporal validation.",
            bid_strategy="Lead with validation rigor.",
            screening_questions=["Target setup", "Metrics", "Censoring"],
        )

    agent._parse_response = fake_parse_response  # type: ignore[method-assign]

    request = GenerateBidRequest(
        platform="upwork",
        description=(
            "Validating an employee turnover classification model with 30, 60, and 90-day windows. "
            "Need XGBoost, LightGBM, CatBoost, survival analysis, SHAP, Python, pandas, scikit-learn, and SQL."
        ),
    )

    analysis = agent.analyze_job(request)

    assert analysis.screening_questions == []


def test_provider_probe_keeps_openai_on_bad_probe_request() -> None:
    class FakeResponses:
        def __init__(self) -> None:
            self.kwargs = {}

        def create(self, **kwargs):  # type: ignore[no-untyped-def]
            self.kwargs = kwargs
            request = httpx.Request("POST", "https://api.openai.test/v1/responses")
            response = httpx.Response(400, request=request)
            raise BadRequestError("Invalid max_output_tokens", response=response, body=None)

    class FakeClient:
        def __init__(self) -> None:
            self.responses = FakeResponses()

    client = FakeClient()
    agent = object.__new__(BidAgent)
    agent.settings = SimpleNamespace(
        gemini_api_key="gemini-key",
        gemini_fallback_model="gemini-2.5-flash",
        model="gpt-5.4-mini",
    )
    agent._client = client

    assert agent._probe_openai() == "openai"
    assert client.responses.kwargs["max_output_tokens"] == 16
