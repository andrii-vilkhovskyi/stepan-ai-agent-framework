"""Tests that the reviewer agent definitions + seed corpus ship correctly."""

from pathlib import Path

from autopilot.review.corpus import RuleFile


_ROOT = Path(__file__).resolve().parents[1]
_AGENTS = _ROOT / "template" / ".claude" / "agents"
_RULES = _ROOT / "template" / ".ai" / "autopilot" / "review" / "rules"


def test_reviewer_agent_files_exist_and_are_opus_with_gitlab_mcp() -> None:
    for name in ("reviewer-style", "reviewer-logic"):
        text = (_AGENTS / f"{name}.md").read_text(encoding="utf-8")
        assert f"name: {name}" in text
        assert "model: opus" in text
        assert "gitlab-mr" in text


def test_seed_rule_corpus_parses_and_is_non_empty() -> None:
    style = RuleFile.load(_RULES / "style.md")
    logic = RuleFile.load(_RULES / "logic.md")
    assert style.category == "style" and style.rules
    assert logic.category == "logic" and logic.rules
    assert all(r.summary for r in style.rules + logic.rules)
