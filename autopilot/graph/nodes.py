"""Per-ticket LangGraph node functions.

Each node takes ``(state, ctx)`` and returns the partial ``TicketState``
update LangGraph merges. Nodes never raise on expected failures — they
route to ABORTED via ``node_abort`` so one bad ticket never kills a batch.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from autopilot.governor.progress import (
    ConvergeDecision,
    NoProgressDetector,
    fingerprint,
)
from autopilot.graph.context import PipelineContext
from autopilot.graph.scheduler import schedule_batches
from autopilot.plugins.base import ReviewThread, Task
from autopilot.runner import AgentInvocation
from autopilot.state.model import TicketState, TicketStatus


_TERMINAL = {"success", "failed"}
_FAIL_RE = re.compile(r"(\S+)\s+FAILED")


def node_ingest(state: TicketState, ctx: PipelineContext) -> dict[str, Any]:
    """Read the Jira issue, linked Confluence docs, and the tasks-page DAG."""
    ticket = state["ticket"]
    ctx.tracker.get_issue(ticket)
    tasks = ctx.tracker.tasks_page(ticket)
    if not tasks:
        return node_abort(state, ctx, reason="no tasks on Confluence tasks page")
    return {
        "status": TicketStatus.IMPLEMENTING.value,
        "docs": ctx.tracker.get_linked_docs(ticket),
        "tasks": tasks,
    }


def node_worktree(state: TicketState, ctx: PipelineContext) -> dict[str, Any]:
    """Create the ticket branch + worktree; pin COMPOSE_PROJECT_NAME."""
    ticket = state["ticket"]
    branch = ticket
    worktree = ctx.git.create_worktree(branch, ticket)
    return {
        "branch": branch,
        "worktree": str(worktree),
        "compose_project": f"ap-{ticket}",
    }


def node_abort(state: TicketState, ctx: PipelineContext, *, reason: str) -> dict[str, Any]:
    """Record an abort reason, comment on the ticket, and notify."""
    ticket = state["ticket"]
    ctx.tracker.comment(ticket, reason)
    ctx.notifier.notify("autopilot.abort", {"ticket": ticket, "reason": reason})
    return {"status": TicketStatus.ABORTED.value, "abort_reason": reason}


def _run_task(state: TicketState, ctx: PipelineContext, task: Task) -> tuple[str, bool]:
    """Dispatch one implement task through AgentRunner; return (id, ok)."""
    worktree = Path(str(state["worktree"]))
    inv = AgentInvocation(
        agent=f"implement-{task.scope}",
        prompt=task.body,
        model=ctx.model_for("implement"),
        system_prompt=(
            "Implement exactly this task. Test tasks write failing tests; "
            "impl tasks make them pass. Never weaken a test."
        ),
        allowed_tools=["Read", "Edit", "Write", "Bash"],
        cwd=worktree,
        mcp_config=ctx.mcp_config,
    )
    result = ctx.runner.run(inv)
    if result.ok:
        ctx.git.commit(worktree, f"autopilot({task.id}): implement")
    return task.id, result.ok


def node_implement(state: TicketState, ctx: PipelineContext) -> dict[str, Any]:
    """Run every task scope-aware-parallel, then the local quality gate."""
    batches = schedule_batches(list(state["tasks"]))
    for batch in batches:
        with ThreadPoolExecutor(max_workers=len(batch)) as pool:
            outcomes = list(pool.map(lambda t: _run_task(state, ctx, t), batch))
        failed = [tid for tid, ok in outcomes if not ok]
        if failed:
            return node_abort(state, ctx, reason=f"task {failed[0]} failed to implement")
    gate = ctx.gate.run(Path(str(state["worktree"])), state["ticket"])
    if not gate.ok:
        return node_abort(state, ctx, reason=f"local gate red: {gate.logs}")
    return {"status": TicketStatus.REVIEWING.value}


_NodeFn = Callable[[TicketState, PipelineContext], dict[str, Any]]


def node_push(state: TicketState, ctx: PipelineContext) -> dict[str, Any]:
    """Push the ticket branch so CI (incl. regen-test-dump) self-triggers."""
    ctx.forge.push(str(state["branch"]), Path(str(state["worktree"])))
    return {}


def node_open_mr(state: TicketState, ctx: PipelineContext) -> dict[str, Any]:
    """Open the MR and record its id on the state."""
    mr_id = ctx.forge.open_mr(
        str(state["branch"]),
        title=f"{state['ticket']}: autopilot",
        description=f"Autopilot run for {state['jira_url']}.",
    )
    return {"mr_id": mr_id}


def node_review(flavor: str) -> _NodeFn:
    """Build a review node for ``flavor`` ('style' | 'logic')."""

    def _node(state: TicketState, ctx: PipelineContext) -> dict[str, Any]:
        focus = (
            "code style and project conventions"
            if flavor == "style"
            else "logic correctness, security, robustness, edge cases"
        )
        inv = AgentInvocation(
            agent=f"reviewer-{flavor}",
            prompt=(
                f"Review merge request {state['mr_id']} focusing on {focus}. "
                f"Post each finding as a GitLab MR thread via the gitlab-mr MCP."
            ),
            model=ctx.model_for("review"),
            system_prompt=f"You are the {flavor} reviewer. Post findings as MR threads.",
            allowed_tools=[
                "Read",
                "mcp__gitlab-mr__create_merge_request_thread",
                "mcp__gitlab-mr__get_merge_request_diffs",
            ],
            cwd=Path(str(state["worktree"])),
            mcp_config=ctx.mcp_config,
        )
        ctx.runner.run(inv)
        return {}

    return _node


def node_ci_wait(
    state: TicketState,
    ctx: PipelineContext,
    *,
    max_polls: int = 120,
    sleep: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Poll pipeline status until terminal or ``max_polls`` exhausted."""
    sleeper = sleep or (lambda _s: None)
    state_str = "unknown"
    for _ in range(max_polls):
        status = ctx.forge.pipeline_status(str(state["mr_id"]))
        state_str = status.state
        if state_str in _TERMINAL:
            break
        sleeper(10.0)
    return {"pipeline_state": state_str}


def _fix_one(state: TicketState, ctx: PipelineContext, thread: ReviewThread, logs: str) -> str:
    """Dispatch one fixer call for ``thread``; return the thread id fixed."""
    worktree = Path(str(state["worktree"]))
    inv = AgentInvocation(
        agent="fixer",
        prompt=(
            f"Resolve this review thread on MR {state['mr_id']}:\n{thread.body}\n"
            f"File: {thread.file_path}:{thread.line}\nCI logs:\n{logs[:4000]}"
        ),
        model=ctx.model_for("fix"),
        system_prompt="Fix the issue minimally. Never weaken a test.",
        allowed_tools=["Read", "Edit", "Write", "Bash"],
        cwd=worktree,
        mcp_config=ctx.mcp_config,
    )
    ctx.runner.run(inv)
    ctx.git.commit(worktree, f"autopilot(fix): {thread.thread_id}")
    return thread.thread_id


def node_fix_loop(state: TicketState, ctx: PipelineContext) -> dict[str, Any]:
    """Dispatch parallel fixers for every unresolved thread, then re-push."""
    mr_id = str(state["mr_id"])
    threads = ctx.forge.unresolved_threads(mr_id)
    logs = ctx.forge.pipeline_logs(mr_id)
    if threads:
        with ThreadPoolExecutor(max_workers=len(threads)) as pool:
            fixed = list(pool.map(lambda t: _fix_one(state, ctx, t, logs), threads))
        for tid in fixed:
            ctx.forge.resolve_thread(mr_id, tid)
        ctx.forge.push(str(state["branch"]), Path(str(state["worktree"])))
    return {}


def _converge_fingerprint(state: TicketState, ctx: PipelineContext) -> str:
    """Build the no-progress signature from the diff, failing tests, and threads.

    Per the M3 contract the signature derives from the current diff,
    ``GateResult.logs`` failing-test names, **and** the sorted ids of the
    still-unresolved :class:`ReviewThread`s. Folding the thread-id set in means
    a round that resolved one thread and surfaced another counts as progress
    (distinct signature) even when the diff and failing tests are unchanged.
    """
    mr_id = str(state["mr_id"])
    diff = ctx.git.current_diff(Path(str(state["worktree"])))
    logs = ctx.forge.pipeline_logs(mr_id)
    failing = _FAIL_RE.findall(logs)
    thread_ids = sorted(t.thread_id for t in ctx.forge.unresolved_threads(mr_id))
    return fingerprint(diff=diff, failing_tests=failing + thread_ids)


_NEEDS_HUMAN_REASON = {
    ConvergeDecision.ABORT_NO_PROGRESS: "no-progress",
    ConvergeDecision.ABORT_CAPPED: "capped",
}


def node_converge(state: TicketState, ctx: PipelineContext) -> dict[str, Any]:
    """Evaluate the no-progress detector and emit the next route as a channel update.

    This is the converge graph node: it performs the *stateful* evaluation
    (recording the fix-attempt fingerprint, incrementing the round counter) and
    returns the routing decision via the ``converge_route`` channel — the
    documented LangGraph contract — instead of mutating state from inside the
    conditional-edge function. A stuck fix-loop (repeated signature or exceeded
    fix-round cap) emits ``needs_human`` with a distinguishable ``abort_reason``
    (``no-progress`` / ``capped``); a clean pipeline emits ``handoff``; otherwise
    ``ci_wait`` to keep iterating.
    """
    mr_id = str(state["mr_id"])
    status = ctx.forge.pipeline_status(mr_id)
    threads = ctx.forge.unresolved_threads(mr_id)
    if status.state == "success" and not threads:
        return {"converge_route": "handoff"}
    detector = NoProgressDetector(caps=ctx.caps)
    decision = detector.evaluate(state, _converge_fingerprint(state, ctx))
    if decision is ConvergeDecision.CONTINUE:
        return {"converge_route": "ci_wait"}
    return {"converge_route": "needs_human", "abort_reason": _NEEDS_HUMAN_REASON[decision]}


def converge_route(state: TicketState) -> str:
    """Read-only routing label: 'handoff' | 'ci_wait' | 'needs_human'.

    The stateful evaluation lives in :func:`node_converge`, which writes the
    decision to the ``converge_route`` channel; this conditional-edge function
    only reads it (defaulting to ``needs_human`` if absent), so it performs no
    state mutation and survives a checkpoint resume between node and routing.
    """
    return state.get("converge_route") or "needs_human"


def node_needs_human(state: TicketState, ctx: PipelineContext, *, reason: str) -> dict[str, Any]:
    """Flag the ticket for a human: comment, notify ``ticket_needs_human``, stop.

    Distinct from :func:`node_abort` (an expected dead-end like "no tasks");
    this is a converged-but-stuck handoff that a person must pick up.
    """
    ticket = state["ticket"]
    ctx.tracker.comment(ticket, f"Autopilot needs a human: {reason}")
    ctx.notifier.notify("ticket_needs_human", {"ticket": ticket, "reason": reason})
    return {"status": TicketStatus.NEEDS_HUMAN.value, "abort_reason": reason}


def node_handoff(state: TicketState, ctx: PipelineContext) -> dict[str, Any]:
    """Move Jira to Ready to Deploy, delete the tasks page, notify. No merge."""
    ticket = state["ticket"]
    ctx.tracker.transition(ticket, "Ready to Deploy")
    ctx.tracker.delete_tasks_page(ticket)
    ctx.notifier.notify("autopilot.handoff", {"ticket": ticket, "mr_id": state["mr_id"]})
    return {"status": TicketStatus.DONE.value}
