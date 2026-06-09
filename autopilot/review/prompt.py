"""Assemble a reviewer :class:`AgentInvocation` from the rule corpus.

Pure string assembly: the rendered rule checklist becomes the agent's
``--append-system-prompt`` and the MR id + diff become the stdin prompt. The
reviewer is told to post each finding as a GitLab MR thread; the autopilot
node (Task 39) is the one that actually runs it and double-posts via Forge.
"""

from __future__ import annotations

from pathlib import Path

from ..runner import AgentInvocation
from .corpus import RuleFile


_REVIEW_TOOLS = [
    "Read",
    "Grep",
    "Glob",
    "Bash",
    "mcp__gitlab-mr__create_merge_request_thread",
    "mcp__gitlab-mr__create_merge_request_note",
]

_INSTRUCTION = (
    "You are a {agent} reviewer for a GitLab merge request. Review the diff "
    "STRICTLY against the numbered rules below. For EACH violation, post one "
    "GitLab thread on the MR via the gitlab-mr MCP, anchored to the file and "
    "line. Do not summarise; post inline. Report nothing that does not violate "
    "a rule.\n\nRULES:\n{rules}"
)


def _render_checklist(rule_file: RuleFile) -> str:
    """Render the corpus as a numbered checklist for the system prompt."""
    if not rule_file.rules:
        return f"(no {rule_file.category} rules seeded yet — apply general best practice)"
    lines = []
    for idx, rule in enumerate(rule_file.rules, start=1):
        suffix = f" — {rule.body}" if rule.body else ""
        lines.append(f"{idx}. {rule.summary}{suffix}")
    return "\n".join(lines)


def build_review_invocation(
    *,
    agent: str,
    model: str,
    rule_file: RuleFile,
    mr_id: str,
    diff: str,
    worktree: Path,
) -> AgentInvocation:
    """Build the headless invocation for one reviewer pass on ``mr_id``."""
    system_prompt = _INSTRUCTION.format(
        agent=rule_file.category,
        rules=_render_checklist(rule_file),
    )
    prompt = (
        f"Review merge request {mr_id}. Post each finding as a GitLab thread.\n\n"
        f"DIFF:\n{diff or '(diff unavailable — read changed files in the worktree)'}"
    )
    return AgentInvocation(
        agent=agent,
        prompt=prompt,
        model=model,
        system_prompt=system_prompt,
        allowed_tools=list(_REVIEW_TOOLS),
        cwd=worktree,
    )
