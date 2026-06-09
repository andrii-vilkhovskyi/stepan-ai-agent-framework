"""Wire one reviewer agent: AgentRunner -> parse findings -> Forge threads.

These are the corpus-driven style/logic review passes. Each loads its
category's rule corpus, runs the opus-4.8 reviewer headlessly, and posts
every parsed finding as a real GitLab thread. A failed run posts nothing and
surfaces ``quota_limit_hit`` so the governor can pause rather than abort.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..plugins.base import Forge
from ..runner import AgentRunnerLike
from .corpus import RuleFile
from .findings import parse_findings, post_findings
from .prompt import build_review_invocation


@dataclass(frozen=True)
class ReviewOutcome:
    """Result of one review node: success flag, posted thread ids, quota flag."""

    ok: bool
    thread_ids: list[str]
    quota_limit_hit: bool


def run_review(
    *,
    agent: str,
    category: str,
    runner: AgentRunnerLike,
    forge: Forge,
    rules_dir: Path,
    model: str,
    mr_id: str,
    diff: str,
    worktree: Path,
) -> ReviewOutcome:
    """Run ``agent`` against ``mr_id`` and post its findings as MR threads."""
    rule_file = RuleFile.load(rules_dir / f"{category}.md")
    inv = build_review_invocation(
        agent=agent,
        model=model,
        rule_file=rule_file,
        mr_id=mr_id,
        diff=diff,
        worktree=worktree,
    )
    result = runner.run(inv)
    if not result.ok:
        return ReviewOutcome(ok=False, thread_ids=[], quota_limit_hit=result.quota_limit_hit)
    thread_ids = post_findings(forge, mr_id, parse_findings(result.text))
    return ReviewOutcome(ok=True, thread_ids=thread_ids, quota_limit_hit=False)


def review_style_node(
    *,
    runner: AgentRunnerLike,
    forge: Forge,
    rules_dir: Path,
    model: str,
    mr_id: str,
    diff: str,
    worktree: Path,
) -> ReviewOutcome:
    """The style review pass."""
    return run_review(
        agent="reviewer-style",
        category="style",
        runner=runner,
        forge=forge,
        rules_dir=rules_dir,
        model=model,
        mr_id=mr_id,
        diff=diff,
        worktree=worktree,
    )


def review_logic_node(
    *,
    runner: AgentRunnerLike,
    forge: Forge,
    rules_dir: Path,
    model: str,
    mr_id: str,
    diff: str,
    worktree: Path,
) -> ReviewOutcome:
    """The logic/security/robustness review pass."""
    return run_review(
        agent="reviewer-logic",
        category="logic",
        runner=runner,
        forge=forge,
        rules_dir=rules_dir,
        model=model,
        mr_id=mr_id,
        diff=diff,
        worktree=worktree,
    )
