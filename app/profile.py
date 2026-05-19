from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.config import Settings


@dataclass(frozen=True)
class AgentContext:
    profile: str
    bid_rules: str
    banned_phrases: list[str]


def _read_text(path: Path, fallback: str) -> str:
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return fallback.strip()


def _read_lines(path: Path, fallback: list[str]) -> list[str]:
    if not path.exists():
        return fallback
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def load_agent_context(settings: Settings) -> AgentContext:
    profile = _read_text(
        settings.profile_path,
        "Alex - AI Automation Engineer\nCore stack: Python, FastAPI, React, OpenAI API.",
    )
    bid_rules = _read_text(
        settings.rules_path,
        "Open with the client problem, explain a concrete solution, mention relevant proof, and end with one specific question.",
    )
    banned_phrases = _read_lines(
        settings.banned_phrases_path,
        ["delve", "testament", "tapestry", "I am writing to express my interest"],
    )
    return AgentContext(profile=profile, bid_rules=bid_rules, banned_phrases=banned_phrases)

