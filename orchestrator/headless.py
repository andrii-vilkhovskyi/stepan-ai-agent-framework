"""Headless Stage 2 — run one ready task via ``claude -p`` (stream-json).

This is the unattended counterpart of ``stepan feature build``: instead of
an interactive CTO session dispatching specialists via the in-session Task
tool, the launcher invokes the task's assigned specialist directly as a
headless ``claude -p`` run. Files remain the handoff medium:

- the event stream is written verbatim to
  ``.ai/state/sessions/<task_id>/<utc-stamp>.jsonl`` (machine-written
  transcript — no convention required),
- ``cost_usd`` and ``session_id`` from the final result event are recorded
  in the task file's frontmatter,
- task status advances through the legal state machine
  (``ready → in_progress → done`` on success, ``→ blocked`` on failure).

The module stays a *launcher*: it schedules one process and records the
outcome. All reasoning happens inside the Claude session. It is also the
foundation the ``feature/autopilot`` branch builds on (loop over the
``blocked_by`` frontier, budgets, retries).
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import AgentConfig, ProjectConfig
from .features import Feature
from .launcher import _build_env, _compose_system_prompt, _resolve_claude_bin
from .tasks import Task


DEFAULT_MAX_TURNS = 50
DEFAULT_TIMEOUT_S = 3600.0


class HeadlessError(RuntimeError):
    """Raised when a headless run cannot be started."""


@dataclass
class HeadlessResult:
    """Outcome of one headless task run."""

    task_id: str
    returncode: int
    session_id: str | None
    cost_usd: float | None
    is_error: bool
    result_text: str
    transcript_path: Path
    final_status: str

    def render(self) -> str:
        """One-paragraph human summary for the CLI."""
        cost = f"${self.cost_usd:.4f}" if self.cost_usd is not None else "unknown"
        lines = [
            f"task {self.task_id}: {self.final_status} (exit {self.returncode}, cost {cost})",
            f"  transcript: {self.transcript_path}",
        ]
        if self.session_id:
            lines.append(f"  session: {self.session_id} (resume with --resume)")
        if self.result_text:
            lines.append(f"  result: {self.result_text[:400]}")
        return "\n".join(lines)


def run_task(
    config: ProjectConfig,
    feature: Feature,
    task: Task,
    *,
    claude_bin: str | None = None,
    max_turns: int = DEFAULT_MAX_TURNS,
    timeout: float = DEFAULT_TIMEOUT_S,
    permission_mode: str = "acceptEdits",
) -> HeadlessResult:
    """Run ``task`` headlessly with its assigned specialist and record everything."""
    agent = _resolve_agent(config, task)
    workspace = _workspace_for(config, feature, agent)
    argv = build_argv(
        config,
        feature,
        task,
        agent,
        workspace,
        claude_bin=_resolve_claude_bin(claude_bin),
        max_turns=max_turns,
        permission_mode=permission_mode,
    )

    store = feature.task_store()
    store.update_status(task.id, "in_progress")

    transcript = _transcript_path(config, task.id)
    transcript.parent.mkdir(parents=True, exist_ok=True)

    session_id: str | None = None
    cost_usd: float | None = None
    is_error = True
    result_text = ""
    try:
        proc = subprocess.run(
            argv,
            cwd=str(config.root),
            env=_build_env(agent),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout if isinstance(exc.stdout, str) else ""
        transcript.write_text(stdout or "", encoding="utf-8")
        store.update_status(task.id, "blocked")
        return HeadlessResult(
            task_id=task.id,
            returncode=-1,
            session_id=None,
            cost_usd=None,
            is_error=True,
            result_text=f"timed out after {timeout:.0f}s",
            transcript_path=transcript,
            final_status="blocked",
        )

    transcript.write_text(proc.stdout or "", encoding="utf-8")
    for event in _iter_events(proc.stdout or ""):
        if event.get("type") == "system" and event.get("subtype") == "init":
            session_id = event.get("session_id") or session_id
        if event.get("type") == "result":
            session_id = event.get("session_id") or session_id
            cost_usd = _as_float(event.get("total_cost_usd"))
            is_error = bool(event.get("is_error", False))
            result_text = str(event.get("result") or "")

    success = proc.returncode == 0 and not is_error
    final_status = "done" if success else "blocked"

    fresh = store.get(task.id)
    if session_id is not None:
        fresh.extra["session_id"] = session_id
    if cost_usd is not None:
        fresh.extra["cost_usd"] = cost_usd
    store.write(fresh)
    store.update_status(task.id, final_status)

    if not success and not result_text:
        result_text = (proc.stderr or "").strip()[:400]

    return HeadlessResult(
        task_id=task.id,
        returncode=proc.returncode,
        session_id=session_id,
        cost_usd=cost_usd,
        is_error=is_error,
        result_text=result_text,
        transcript_path=transcript,
        final_status=final_status,
    )


def build_argv(
    config: ProjectConfig,
    feature: Feature,
    task: Task,
    agent: AgentConfig,
    workspace: Path,
    *,
    claude_bin: str,
    max_turns: int,
    permission_mode: str,
) -> list[str]:
    """Render the headless ``claude -p`` invocation for one task."""
    system_prompt = _compose_system_prompt(config, agent.name, is_build=True)
    argv = [
        claude_bin,
        "-p",
        dispatch_prompt(config, feature, task, workspace),
        "--model",
        agent.model,
        "--append-system-prompt",
        system_prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--max-turns",
        str(max_turns),
        "--permission-mode",
        permission_mode,
    ]
    extra_dirs = config.add_dirs_for(agent, workspace=workspace, feature_repos=feature.repos)
    for extra in extra_dirs:
        argv += ["--add-dir", str(extra)]
    mcp_config = config.mcp_for(agent)
    if mcp_config.is_file():
        argv += ["--mcp-config", str(mcp_config), "--strict-mcp-config"]
    return argv


def dispatch_prompt(
    config: ProjectConfig,
    feature: Feature,
    task: Task,
    workspace: Path,
) -> str:
    """Build the specialist's dispatch prompt — same contract the CTO uses."""
    lines = [
        f"# Task: {task.title}",
        "",
        f"You are dispatched headlessly to implement task `{task.id}` of",
        f"feature `{feature.slug}`. There is no user in the loop — work",
        "autonomously, follow the acceptance criteria exactly, and stop",
        "when they are met.",
        "",
        f"Workspace (make all code changes here): {workspace}",
        f"Task file: {task.path}",
        f"Technical contract (design.md): {feature.design_md}",
        f"Behavioral target (feature.md): {feature.feature_md}",
        "",
        "## Task body",
        "",
        task.body.strip(),
        "",
        "## Protocol",
        "",
        "- Read design.md and the files of interest before editing.",
        "- Implement with tests; run the project's test suite for the area",
        "  you touched before finishing.",
        "- Append a `## Result` section to the task file: files changed,",
        "  tests run, open issues. Do NOT change the task's `status:` —",
        "  the launcher records it from your exit state.",
        "- If the task is ambiguous or a dependency is broken, append a",
        "  `## Blocker` section to the task file explaining why, and stop.",
        "",
        "**Code exploration:** LSP is your primary tool (`goToDefinition`,",
        "`findReferences`, `documentSymbol`, `workspaceSymbol`). Reserve",
        "Read/Grep for non-code files. Never read an entire file to find",
        "a symbol.",
    ]
    return "\n".join(lines)


# ----- helpers -----------------------------------------------------------


def _resolve_agent(config: ProjectConfig, task: Task) -> AgentConfig:
    if not task.assignee:
        raise HeadlessError(f"task {task.id!r} has no assignee — cannot dispatch headlessly")
    agent = config.get_agent(task.assignee)
    if not agent.is_implementation:
        raise HeadlessError(
            f"task {task.id!r} is assigned to {task.assignee!r} (stage "
            f"{agent.stage!r}); headless runs only dispatch implementation agents"
        )
    return agent


def _workspace_for(config: ProjectConfig, feature: Feature, agent: AgentConfig) -> Path:
    """Feature worktree for the agent's primary repo if present, else the repo."""
    repo_name = agent.repo or next(iter(config.repos), None)
    if repo_name is not None:
        worktree = feature.worktree_path_for(repo_name)
        if worktree.is_dir():
            return worktree
    return config.repo_path(agent.repo)


def _transcript_path(config: ProjectConfig, task_id: str) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return config.sessions_dir / task_id / f"{stamp}.jsonl"


def _iter_events(stream: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for raw_line in stream.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            events.append(parsed)
    return events


def _as_float(value: Any) -> float | None:  # noqa: ANN401  # stream-json is untyped
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
