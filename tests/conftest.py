"""Shared pytest configuration and fixtures for the test suite."""
from __future__ import annotations


def pytest_addoption(parser):
    parser.addoption(
        "--llm-judge", action="store_true", default=False,
        help="Run LLM-as-judge scoring (requires OPENAI_API_KEY, costs money)",
    )
