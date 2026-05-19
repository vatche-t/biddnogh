from pathlib import Path

from app.config import Settings
from app.profile import load_agent_context


def test_load_agent_context_from_files(tmp_path: Path) -> None:
    profile = tmp_path / "profile.md"
    rules = tmp_path / "rules.md"
    banned = tmp_path / "banned.txt"
    profile.write_text("Profile text", encoding="utf-8")
    rules.write_text("Rules text", encoding="utf-8")
    banned.write_text("# comment\nbad phrase\n", encoding="utf-8")

    settings = Settings(
        profile_path=profile,
        rules_path=rules,
        banned_phrases_path=banned,
        disable_web_search=True,
    )
    context = load_agent_context(settings)

    assert context.profile == "Profile text"
    assert context.bid_rules == "Rules text"
    assert context.banned_phrases == ["bad phrase"]

