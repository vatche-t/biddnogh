from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import uuid
from typing import Any, TypeVar

from langgraph.checkpoint.sqlite import SqliteSaver
from openai import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    OpenAI,
    PermissionDeniedError,
    RateLimitError,
)
from pydantic import BaseModel
from tenacity import retry, retry_if_exception, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.config import Settings, get_settings
from app.costs import CostTracker
from app.rag import BidRAGStore
from app.formatting import normalize_bid_draft, strengthen_direct_answer_draft
from app.profile import AgentContext, load_agent_context
from app.prompts import analysis_prompt, match_prompt, research_prompt, revision_prompt, score_prompt, writer_prompt
from app.quality import filter_client_screening_questions, run_quality_checks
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
from app.logger import RunLogger
from app.workflow import build_bid_workflow, state_to_response

logger = logging.getLogger(__name__)

ParsedModel = TypeVar("ParsedModel", bound=BaseModel)
RetryableOpenAIError = (APIConnectionError, APITimeoutError, InternalServerError, RateLimitError)


class BidAgent:
    def __init__(
        self,
        settings: Settings | None = None,
        client: OpenAI | None = None,
        context: AgentContext | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._client = client
        self.context = context or load_agent_context(self.settings)
        self._cost_tracker = CostTracker(self.settings.costs_db_path)
        self._rag = BidRAGStore(self.settings.rag_db_path, self.client)
        self.prompt_version = self._compute_prompt_version()
        self._checkpointer = self._create_checkpointer()
        self._workflow = build_bid_workflow(self).compile(checkpointer=self._checkpointer)
        self._run_logger = RunLogger(self.settings.log_path, self._cost_tracker)
        # Probe OpenAI on startup — switch to Gemini automatically if unavailable
        self.active_provider: str = self._probe_openai()

    def _compute_prompt_version(self) -> str:
        from app.prompts import (
            analysis_prompt,
            critique_prompt,
            match_prompt,
            research_prompt,
            revision_prompt,
            score_prompt,
            writer_prompt,
        )
        from app.schemas import (
            BidDraft,
            JobAnalysis,
            ProfileMatch,
            QualityReport,
            ResearchSummary,
        )

        dummy_request = GenerateBidRequest(
            description="Placeholder job post for prompt version hashing purposes only.",
            platform="upwork",
            tone="direct",
            include_milestones=True,
        )
        dummy_analysis = JobAnalysis(
            platform="upwork",
            project_summary="Dummy summary",
            client_pain="Dummy pain",
            bid_strategy="Dummy strategy",
        )
        dummy_research = ResearchSummary(solution_angle="Dummy angle")
        dummy_match = ProfileMatch()
        dummy_draft = BidDraft(
            platform="upwork",
            preview_hook="Dummy hook",
            proposal="Dummy proposal",
            copy_ready_text="Dummy copy",
            suggested_terms="Dummy terms",
        )
        dummy_quality = QualityReport(passed=True)

        all_prompts = [
            score_prompt(dummy_request),
            analysis_prompt(dummy_request),
            research_prompt(dummy_request, dummy_analysis),
            match_prompt(dummy_analysis, dummy_research, self.context.profile),
            writer_prompt(dummy_request, self.context, dummy_analysis, dummy_research, dummy_match),
            revision_prompt(
                request=dummy_request,
                context=self.context,
                analysis=dummy_analysis,
                research=dummy_research,
                quality=dummy_quality,
                draft_json=dummy_draft.model_dump_json(),
            ),
            critique_prompt(dummy_request, dummy_draft, self.context, dummy_analysis),
        ]
        combined = json.dumps(all_prompts, sort_keys=True)
        return hashlib.sha256(combined.encode()).hexdigest()[:16]

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            self._client = OpenAI()
        return self._client

    @property
    def rag(self) -> BidRAGStore:
        return self._rag

    def generate_bid(self, request: GenerateBidRequest) -> GenerateBidResponse:
        run_id = str(uuid.uuid4())
        logger.info("generate_bid start run_id=%s platform=%s", run_id, request.platform)
        state = self._workflow.invoke(
            {
                "request": request.model_dump(),
                "run_id": run_id,
                "revision_count": 0,
            },
            {
                "configurable": {"thread_id": run_id},
                "metadata": {
                    "run_id": run_id,
                    "prompt_version": self.prompt_version,
                    "platform": request.platform,
                    "model": request.model or self.settings.model,
                },
            },
            durability="sync",
        )
        logger.info(
            "generate_bid done run_id=%s quality_passed=%s timings=%s",
            run_id,
            state.get("quality", {}).get("passed"),
            state.get("node_timings"),
        )
        self._run_logger.log(state, prompt_version=self.prompt_version)
        # Store bid for future RAG retrieval
        draft_state = state.get("draft", {})
        proposal_text = draft_state.get("copy_ready_text", "") if draft_state else ""
        if proposal_text:
            self._rag.store(
                run_id=run_id,
                job_text=request.description,
                proposal=proposal_text,
                platform=str(state.get("analysis", {}).get("platform", request.platform)),
            )
        return state_to_response(state)

    def score_job(self, request: GenerateBidRequest) -> JobScore:
        return self._parse_response(
            output_type=JobScore,
            model=self.settings.research_model,
            messages=score_prompt(request),
        )

    def analyze_job(self, request: GenerateBidRequest) -> JobAnalysis:
        analysis = self._parse_response(
            output_type=JobAnalysis,
            model=request.model or self.settings.model,
            messages=analysis_prompt(request),
        )
        analysis.screening_questions = filter_client_screening_questions(
            request.description,
            analysis.screening_questions,
        )
        return analysis

    def research_job(self, request: GenerateBidRequest, analysis: JobAnalysis) -> ResearchSummary:
        tools: list[dict[str, Any]] = []
        if not self.settings.disable_web_search:
            tools.append({
                "type": "web_search",
                "search_context_size": "medium",
            })

        return self._parse_response(
            output_type=ResearchSummary,
            model=request.model or self.settings.research_model,
            messages=research_prompt(request, analysis),
            tools=tools or None,
            max_tool_calls=self.settings.max_research_tool_calls if tools else None,
        )

    def match_profile(self, analysis: JobAnalysis, research: ResearchSummary) -> ProfileMatch:
        return self._parse_response(
            output_type=ProfileMatch,
            model=self.settings.research_model,
            messages=match_prompt(analysis, research, self.context.profile),
        )

    def write_bid(
        self,
        request: GenerateBidRequest,
        analysis: JobAnalysis,
        research: ResearchSummary,
        match: ProfileMatch | None = None,
    ) -> BidDraft:
        # Retrieve similar past bids that got responses
        similar_bids = self._rag.retrieve(request.description, top_k=3, min_outcome="responded")
        draft = self._parse_response(
            output_type=BidDraft,
            model=request.model or self.settings.model,
            messages=writer_prompt(request, self.context, analysis, research, match, similar_bids=similar_bids or None),
        )
        draft = normalize_bid_draft(draft)
        return strengthen_direct_answer_draft(draft, request.description, analysis.screening_questions)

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
        effective_model = model or request.model or self.settings.model
        revision_effort = (
            self.settings.fallback_reasoning_effort
            if effective_model == self.settings.fallback_model
            else None
        )
        draft = self._parse_response(
            output_type=BidDraft,
            model=effective_model,
            messages=revision_prompt(
                request=request,
                context=self.context,
                analysis=analysis,
                research=research,
                quality=quality,
                draft_json=draft.model_dump_json(indent=2),
                previous_errors=previous_errors,
            ),
            reasoning_effort=revision_effort,
        )
        draft = normalize_bid_draft(draft)
        return strengthen_direct_answer_draft(draft, request.description, analysis.screening_questions)

    def check_quality(
        self,
        request: GenerateBidRequest,
        draft: BidDraft,
        analysis: JobAnalysis | None = None,
    ) -> QualityReport:
        from app.prompts import critique_prompt

        static_report = run_quality_checks(
            draft,
            request,
            self.context.banned_phrases,
            self.context.profile,
            analysis.screening_questions if analysis else None,
        )
        if not static_report.passed:
            return static_report

        llm_report = self._parse_response(
            output_type=QualityReport,
            model=request.model or self.settings.model,
            messages=critique_prompt(request, draft, self.context, analysis),
        )
        advisory_warnings = [
            *(f"Reviewer note: {error}" for error in llm_report.errors),
            *llm_report.warnings,
            *static_report.warnings,
        ]
        return QualityReport(
            passed=True,
            errors=[],
            warnings=advisory_warnings,
            score=llm_report.score,
            revision_guidance=llm_report.revision_guidance,
        )

    def _probe_openai(self) -> str:
        """Send a minimal request to verify OpenAI API access. Returns 'openai' or 'gemini'."""
        if not self.settings.gemini_api_key:
            return "openai"  # no Gemini key — can't fall back anyway
        try:
            self.client.responses.create(
                model=self.settings.model,
                input=[{"role": "user", "content": "1"}],
                max_output_tokens=16,
            )
            logger.info("provider_probe: OpenAI API healthy, using OpenAI")
            return "openai"
        except BadRequestError as exc:
            logger.warning(
                "provider_probe: OpenAI probe request was rejected (%s); keeping OpenAI active",
                str(exc)[:120],
            )
            return "openai"
        except (
            APIConnectionError,
            APITimeoutError,
            AuthenticationError,
            InternalServerError,
            PermissionDeniedError,
            RateLimitError,
        ) as exc:
            logger.warning(
                "provider_probe: OpenAI unavailable (%s: %s), switching to Gemini %s",
                type(exc).__name__, str(exc)[:120], self.settings.gemini_fallback_model,
            )
            return "gemini"
        except Exception as exc:
            logger.warning(
                "provider_probe: OpenAI unavailable (%s: %s), switching to Gemini %s",
                type(exc).__name__, str(exc)[:120], self.settings.gemini_fallback_model,
            )
            return "gemini"

    def set_provider(self, provider: str) -> None:
        """Manually override the active provider ('openai' or 'gemini')."""
        if provider not in ("openai", "gemini"):
            raise ValueError(f"provider must be 'openai' or 'gemini', got {provider!r}")
        self.active_provider = provider
        logger.info("provider_override: active_provider set to %s", provider)

    @staticmethod
    def _is_retryable_gemini_error(exc: Exception) -> bool:
        """Retry transient server errors; fail fast on auth and bad-request errors."""
        msg = str(exc).lower()
        permanent_signals = (
            "status 400", "status 401", "status 403",
            "invalid api key", "permission_denied", "unauthenticated", "bad request",
        )
        return not any(p in msg for p in permanent_signals)

    def _parse_response(
        self,
        output_type: type[ParsedModel],
        model: str,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
        max_tool_calls: int | None = None,
        *,
        reasoning_effort: str | None = None,
    ) -> ParsedModel:
        # Route to Gemini if active_provider is gemini, or if the model is a Gemini model
        if "gemini" in model.lower() or self.active_provider == "gemini":
            gemini_model = model if "gemini" in model.lower() else self.settings.gemini_fallback_model
            return self._parse_response_gemini(output_type, gemini_model, messages, tools)

        kwargs: dict[str, Any] = {
            "model": model,
            "input": messages,
            "text_format": output_type,
            "store": self.settings.store_responses,
        }
        if model.lower().startswith("gpt-5"):
            kwargs["reasoning"] = {"effort": reasoning_effort or self.settings.reasoning_effort}
            kwargs["text"] = {"verbosity": self.settings.verbosity}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if max_tool_calls is not None:
            kwargs["max_tool_calls"] = max_tool_calls

        try:
            response = self._call_responses_parse(**kwargs)
        except RateLimitError as exc:
            if self.settings.gemini_api_key:
                logger.warning(
                    "_parse_response: OpenAI quota/rate-limit exceeded (%s), "
                    "auto-switching to Gemini %s",
                    str(exc)[:80], self.settings.gemini_fallback_model,
                )
                self.active_provider = "gemini"
                return self._parse_response_gemini(
                    output_type, self.settings.gemini_fallback_model, messages, tools
                )
            raise
        if hasattr(response, "usage") and response.usage is not None:
            u = response.usage
            details = getattr(u, "input_tokens_details", None)
            cached = int(getattr(details, "cached_tokens", 0) or 0)
            run_id, node_name = CostTracker.get_context()
            if run_id:
                self._cost_tracker.record(run_id, node_name, model,
                                          int(u.input_tokens or 0),
                                          int(u.output_tokens or 0),
                                          cached)
        parsed = getattr(response, "output_parsed", None)
        if parsed is not None:
            return parsed

        output_text = getattr(response, "output_text", "")
        if output_text:
            return output_type.model_validate_json(output_text)

        raise RuntimeError(f"OpenAI response did not include parsed {output_type.__name__} output.")

    def _parse_response_gemini(
        self,
        output_type: type[ParsedModel],
        model: str,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
    ) -> ParsedModel:
        if not self.settings.gemini_api_key:
            raise ValueError("GEMINI_API_KEY is required to use Gemini models.")

        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.settings.gemini_api_key)

        system_instruction = None
        contents = []
        for msg in messages:
            if msg["role"] == "system":
                system_instruction = msg["content"]
            else:
                role = "user" if msg["role"] == "user" else "model"
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=msg["content"])]))

        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=output_type,
        )
        if system_instruction:
            config.system_instruction = system_instruction

        if tools and any(t.get("type") in {"web_search", "web_search_preview"} for t in tools):
            config.tools = [types.Tool(google_search=types.GoogleSearch())]

        @retry(
            retry=retry_if_exception(self._is_retryable_gemini_error),
            wait=wait_exponential(multiplier=1, min=1, max=8),
            stop=stop_after_attempt(max(1, self.settings.llm_max_retries + 1)),
            reraise=True,
        )
        def _call() -> Any:
            return client.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )

        response = _call()
        if hasattr(response, "usage_metadata") and response.usage_metadata is not None:
            um = response.usage_metadata
            in_tok  = int(getattr(um, "prompt_token_count",    0) or 0)
            out_tok = int(getattr(um, "candidates_token_count", 0) or 0)
            cached  = int(getattr(um, "cached_content_token_count", 0) or 0)
            run_id, node_name = CostTracker.get_context()
            if run_id:
                self._cost_tracker.record(run_id, node_name, model, in_tok, out_tok, cached)
        if response.text:
            return output_type.model_validate_json(response.text)

        raise RuntimeError("Gemini response did not include valid JSON text.")

    def _call_responses_parse(self, **kwargs: Any) -> Any:
        @retry(
            retry=retry_if_exception_type(RetryableOpenAIError),
            wait=wait_exponential(multiplier=1, min=1, max=8),
            stop=stop_after_attempt(max(1, self.settings.llm_max_retries + 1)),
            reraise=True,
        )
        def _call() -> Any:
            return self.client.responses.parse(**kwargs)

        return _call()

    def _create_checkpointer(self) -> SqliteSaver:
        self.settings.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.settings.checkpoint_path, check_same_thread=False)
        checkpointer = SqliteSaver(conn)
        checkpointer.setup()
        return checkpointer


def pretty_response(response: GenerateBidResponse) -> str:
    bid = response.bid
    red_flags = list(dict.fromkeys(response.analysis.red_flags + bid.red_flags))
    payload = {
        "run_id": response.run_id,
        "preview_hook": bid.preview_hook,
        "copy_ready_text": bid.copy_ready_text,
        "screening_answers": [item.model_dump() for item in bid.screening_answers],
        "milestones": [item.model_dump() for item in bid.milestones],
        "suggested_terms": bid.suggested_terms,
        "technical_questions": bid.technical_questions,
        "assumptions": bid.assumptions,
        "red_flags": red_flags,
        "quality": response.quality.model_dump(),
        "sources": response.research.source_urls,
    }
    return json.dumps(payload, indent=2)
