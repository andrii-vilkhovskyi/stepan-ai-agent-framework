"""Assemble the per-ticket pipeline as a checkpointed LangGraph StateGraph."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from langgraph.graph import END, StateGraph

from autopilot.graph.context import PipelineContext
from autopilot.graph.nodes import (
    converge_route,
    node_abort,
    node_ci_wait,
    node_converge,
    node_fix_loop,
    node_handoff,
    node_implement,
    node_ingest,
    node_needs_human,
    node_open_mr,
    node_push,
    node_review,
    node_worktree,
)
from autopilot.state.model import TicketState, TicketStatus


if TYPE_CHECKING:
    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.graph.state import CompiledStateGraph


def _aborted(state: TicketState) -> bool:
    return state["status"] == TicketStatus.ABORTED.value


def build_pipeline(
    ctx: PipelineContext, saver: SqliteSaver
) -> CompiledStateGraph[TicketState, None, TicketState, TicketState]:
    """Wire and compile the per-ticket graph with the SqliteSaver checkpointer."""
    graph: StateGraph[TicketState, None, TicketState, TicketState] = StateGraph(TicketState)

    graph.add_node("ingest", lambda s: node_ingest(s, ctx))
    graph.add_node("setup_worktree", lambda s: node_worktree(s, ctx))
    graph.add_node("implement", lambda s: node_implement(s, ctx))
    graph.add_node("push", lambda s: node_push(s, ctx))
    graph.add_node("open_mr", lambda s: node_open_mr(s, ctx))
    graph.add_node("review_style", lambda s: node_review("style")(s, ctx))
    graph.add_node("review_logic", lambda s: node_review("logic")(s, ctx))
    graph.add_node("ci_wait", lambda s: node_ci_wait(s, ctx))
    graph.add_node("fix_loop", lambda s: node_fix_loop(s, ctx))
    graph.add_node("converge", lambda s: node_converge(s, ctx))
    graph.add_node("handoff", lambda s: node_handoff(s, ctx))
    graph.add_node(
        "abort", lambda s: node_abort(s, ctx, reason=s.get("abort_reason") or "aborted")
    )
    graph.add_node(
        "needs_human",
        lambda s: node_needs_human(s, ctx, reason=s.get("abort_reason") or "needs-human"),
    )

    graph.set_entry_point("ingest")

    def gate(next_node: str) -> Callable[[TicketState], str]:
        return lambda s: "abort" if _aborted(s) else next_node

    graph.add_conditional_edges(
        "ingest", gate("setup_worktree"), {"setup_worktree": "setup_worktree", "abort": "abort"}
    )
    graph.add_edge("setup_worktree", "implement")
    graph.add_conditional_edges("implement", gate("push"), {"push": "push", "abort": "abort"})
    graph.add_edge("push", "open_mr")
    graph.add_edge("open_mr", "review_style")
    graph.add_edge("review_style", "review_logic")
    graph.add_edge("review_logic", "ci_wait")
    graph.add_edge("ci_wait", "fix_loop")
    graph.add_edge("fix_loop", "converge")
    graph.add_conditional_edges(
        "converge",
        converge_route,
        {"handoff": "handoff", "ci_wait": "ci_wait", "needs_human": "needs_human"},
    )
    graph.add_edge("handoff", END)
    graph.add_edge("abort", END)
    graph.add_edge("needs_human", END)

    return graph.compile(checkpointer=saver)
