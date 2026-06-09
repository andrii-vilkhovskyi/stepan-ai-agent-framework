"""``james`` command-line entrypoint (stdlib argparse; ``autopilot`` is a back-compat alias).

M1.1 shipped ``run-agent`` (one headless call) and ``probe-quota`` (a
trivial call that prints the parsed quota snapshot). M1 adds ``doctor``
(verify connections) and ``autopilot <jira-url>`` (run one ticket
unattended to Ready to Deploy). The ``epic`` driver arrives later.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from .preflight import render_table, run_doctor
from .profile import ProfileError, load_profile, resolve_session_env
from .runner import AgentInvocation, AgentRunner, AgentRunnerLike, EnvBindingRunner


_TICKET_RE = re.compile(r"([A-Z][A-Z0-9]+-\d+)")


def _ticket_key(jira_url: str) -> str:
    """Extract the ``PROJECT-123`` key from a Jira URL, or abort."""
    match = _TICKET_RE.search(jira_url)
    if not match:
        raise SystemExit(f"cannot parse a ticket key from {jira_url!r}")
    return match.group(1)


def _serve_webhook(*, secret: str, port: int, serve_fn: object | None) -> int:
    """Construct the :class:`WebhookServer` and hand it to the project's host glue.

    The default ``enqueue`` simply logs; a project supplies ``serve_fn`` (the
    stdlib ``http.server`` host loop) and a real enqueue that routes into the
    ``autopilot <jira-url>`` engine.
    """
    from .webhook import WebhookServer

    def _enqueue(jira_url: str) -> None:
        print(f"[webhook] queued {jira_url}")

    server = WebhookServer(secret=secret, enqueue=_enqueue)
    if serve_fn is None:
        raise SystemExit("no serve_fn configured; webhook host glue is project-supplied")
    serve_fn(server, port)  # type: ignore[operator]
    return 0


def _run_autopilot(
    *,
    jira_url: str,
    runner: AgentRunnerLike,
    cwd: Path,
    context_factory: object | None,
    state_db: Path | None,
) -> int:
    """Run one ticket unattended to Ready to Deploy through the pipeline graph."""
    from .graph.pipeline import build_pipeline
    from .state.checkpoint import open_saver
    from .state.model import TicketStatus, fresh_state

    ticket = _ticket_key(jira_url)
    report = run_doctor(runner=runner, cwd=cwd, mcp_config=None)
    if not report.healthy:
        print(render_table(report.outcomes))
        print(f"[abort] connections unhealthy; not starting {ticket}")
        return 1
    if context_factory is None:
        raise SystemExit("no context_factory configured for this project")
    ctx = context_factory(ticket, cwd, runner)  # type: ignore[operator]
    db = state_db or (cwd / ".ai" / "autopilot" / "state" / f"{ticket}.sqlite")
    with open_saver(db) as saver:
        graph = build_pipeline(ctx, saver)
        final = graph.invoke(
            fresh_state(ticket=ticket, jira_url=jira_url),
            config={"configurable": {"thread_id": ticket}},
        )
    if final["status"] == TicketStatus.DONE.value:
        print(f"{ticket}: Ready to Deploy")
        return 0
    print(f"{ticket}: aborted — {final.get('abort_reason')}")
    return 1


def build_parser() -> argparse.ArgumentParser:
    """Construct the autopilot argument parser."""
    parser = argparse.ArgumentParser(prog="james")
    parser.add_argument(
        "--profile",
        default=None,
        metavar="NAME",
        help="credential profile under .ai/autopilot/profiles/<NAME>.env (default: ambient env)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_agent = sub.add_parser("run-agent", help="run one headless claude call")
    run_agent.add_argument("--agent", required=True)
    run_agent.add_argument("--model", required=True)
    run_agent.add_argument("--prompt", required=True)
    run_agent.add_argument("--system-prompt", default="")
    run_agent.add_argument("--allowed-tools", default="Read")

    sub.add_parser("probe-quota", help="print the current 5-hour quota snapshot")

    sub.add_parser("doctor", help="verify Claude/Atlassian/GitLab connections")

    ap = sub.add_parser("autopilot", help="run one ticket unattended to Ready to Deploy")
    ap.add_argument("jira_url")

    serve = sub.add_parser(
        "serve-webhook", help="serve the Jira-button thin webhook trigger onto the engine"
    )
    serve.add_argument("--port", type=int, default=8787)
    serve.add_argument("--secret", required=True)
    return parser


def main(
    argv: list[str] | None = None,
    *,
    runner: AgentRunner | None = None,
    cwd: Path | None = None,
    context_factory: object | None = None,
    state_db: Path | None = None,
    serve_fn: object | None = None,
) -> int:
    """Entry point. All collaborators are injectable for tests."""
    args = build_parser().parse_args(argv)
    runner = runner or AgentRunner()
    cwd = cwd or Path.cwd()

    # Resolve the credential profile to a per-run env (layered over os.environ,
    # never mutating it) and bind it onto the runner so every spawned agent call
    # — doctor probes and every pipeline node — receives it. No profile → None →
    # the runner inherits the ambient environment unchanged (back-compat).
    try:
        session_env = resolve_session_env(load_profile(args.profile, root=cwd))
    except ProfileError as exc:
        raise SystemExit(str(exc)) from exc
    bound_runner: AgentRunnerLike = EnvBindingRunner(runner=runner, env=session_env)

    if args.command == "serve-webhook":
        return _serve_webhook(secret=args.secret, port=args.port, serve_fn=serve_fn)

    if args.command == "doctor":
        report = run_doctor(runner=bound_runner, cwd=cwd, mcp_config=None)
        print(render_table(report.outcomes))
        return 0 if report.healthy else 1

    if args.command == "autopilot":
        return _run_autopilot(
            jira_url=args.jira_url,
            runner=bound_runner,
            cwd=cwd,
            context_factory=context_factory,
            state_db=state_db,
        )

    if args.command == "probe-quota":
        inv = AgentInvocation(
            agent="probe",
            prompt="hi",
            model="claude-haiku-4-5-20251001",
            system_prompt="",
            allowed_tools=["Read"],
            cwd=cwd,
        )
        result = bound_runner.run(inv)
        if result.quota is None:
            print("no rate_limits reported (raw stdout below):")
            print(result.raw_stdout)
            return 0
        print(
            f"rate_limit status={result.quota.status} "
            f"type={result.quota.rate_limit_type} "
            f"resets_at={result.quota.resets_at}"
        )
        return 0

    if args.command == "run-agent":
        inv = AgentInvocation(
            agent=args.agent,
            prompt=args.prompt,
            model=args.model,
            system_prompt=args.system_prompt,
            allowed_tools=[t for t in args.allowed_tools.split(",") if t],
            cwd=cwd,
        )
        result = bound_runner.run(inv)
        print(result.text if result.ok else f"[error] {result.raw_stderr or result.raw_stdout}")
        return 0 if result.ok else 1

    return 2


def cli() -> None:
    """Console-script shim (``autopilot`` entry point in pyproject)."""
    raise SystemExit(main())
