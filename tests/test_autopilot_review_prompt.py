"""Tests for reviewer prompt/invocation assembly."""

from pathlib import Path

from autopilot.review.corpus import Rule, RuleFile
from autopilot.review.prompt import build_review_invocation


def _rules() -> RuleFile:
    return RuleFile(
        category="style",
        rules=[
            Rule(
                "named-args", "Multiline calls MUST use named arguments.", "", "vault:style-guide"
            )
        ],
    )


def test_build_review_invocation_embeds_rules_and_targets_mr() -> None:
    inv = build_review_invocation(
        agent="reviewer-style",
        model="claude-opus-4-8",
        rule_file=_rules(),
        mr_id="!4242",
        diff="diff --git a/x b/x",
        worktree=Path("/tmp/wt"),
    )
    assert inv.agent == "reviewer-style"
    assert inv.model == "claude-opus-4-8"
    assert "Multiline calls MUST use named arguments." in inv.system_prompt
    assert "1." in inv.system_prompt  # numbered checklist
    assert "!4242" in inv.prompt
    assert "diff --git a/x b/x" in inv.prompt
    assert "Read" in inv.allowed_tools
    assert any(t.startswith("mcp__gitlab-mr__create_merge_request") for t in inv.allowed_tools)
    assert inv.cwd == Path("/tmp/wt")


def test_build_review_invocation_with_empty_corpus_still_valid() -> None:
    inv = build_review_invocation(
        agent="reviewer-logic",
        model="claude-opus-4-8",
        rule_file=RuleFile(category="logic", rules=[]),
        mr_id="!9",
        diff="",
        worktree=Path("/tmp/wt"),
    )
    assert "logic" in inv.system_prompt.lower()
    assert inv.prompt  # never empty — still instructs the reviewer
