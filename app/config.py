from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    model: str = os.getenv("BID_AGENT_MODEL", "gpt-5.5")
    research_model: str = os.getenv("BID_AGENT_RESEARCH_MODEL", "gpt-5.5")
    reasoning_effort: str = os.getenv("BID_AGENT_REASONING_EFFORT", "medium")
    fallback_reasoning_effort: str = os.getenv("BID_AGENT_FALLBACK_REASONING_EFFORT", "low")
    verbosity: str = os.getenv("BID_AGENT_VERBOSITY", "medium")
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY")
    profile_path: Path = Path(os.getenv("BID_AGENT_PROFILE_PATH", "data/my_profile.md"))
    rules_path: Path = Path(os.getenv("BID_AGENT_RULES_PATH", "data/bid_rules.md"))
    banned_phrases_path: Path = Path(
        os.getenv("BID_AGENT_BANNED_PHRASES_PATH", "data/banned_phrases.txt")
    )
    disable_web_search: bool = _as_bool(os.getenv("BID_AGENT_DISABLE_WEB_SEARCH"), False)
    max_research_tool_calls: int = _as_int(os.getenv("BID_AGENT_MAX_RESEARCH_TOOL_CALLS"), 3)
    max_revisions: int = _as_int(os.getenv("BID_AGENT_MAX_REVISIONS"), 3)
    llm_max_retries: int = _as_int(os.getenv("BID_AGENT_LLM_MAX_RETRIES"), 2)
    checkpoint_path: Path = Path(
        os.getenv("BID_AGENT_CHECKPOINT_PATH", "data/bid_agent_checkpoints.sqlite")
    )
    store_responses: bool = _as_bool(os.getenv("BID_AGENT_STORE_RESPONSES"), False)
    log_path: Path = Path(os.getenv("BID_AGENT_LOG_PATH", "data/run_log.jsonl"))
    costs_db_path: Path = Path(os.getenv("BID_AGENT_COSTS_DB_PATH", "data/bid_costs.sqlite"))
    rag_db_path: Path = Path(os.getenv("BID_AGENT_RAG_DB_PATH", "data/bid_rag.sqlite"))
    fallback_model: str = os.getenv("BID_AGENT_FALLBACK_MODEL", "gpt-5.4-mini")
    fallback_model_enabled: bool = _as_bool(os.getenv("BID_AGENT_FALLBACK_MODEL_ENABLED"), True)
    gemini_fallback_model: str = os.getenv("BID_AGENT_GEMINI_FALLBACK_MODEL", "gemini-2.5-flash")
    langsmith_project: str = os.getenv("LANGCHAIN_PROJECT", "freelance-bid-agent")


def get_settings() -> Settings:
    return Settings()
