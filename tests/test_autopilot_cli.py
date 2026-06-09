"""Tests for the autopilot CLI entrypoint."""

import json
import subprocess
from pathlib import Path

import pytest

from autopilot.cli import main
from autopilot.runner import AgentRunner


def _runner_returning(payload: dict[str, object]) -> AgentRunner:
    event = {"type": "result", **payload}

    def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=argv, returncode=0, stdout=json.dumps(event) + "\n", stderr=""
        )

    return AgentRunner(run_fn=fake)


def test_probe_quota_reports_no_quota_on_plain_json(capsys: pytest.CaptureFixture[str]) -> None:
    runner = _runner_returning({"is_error": False, "result": "hi"})
    rc = main(["probe-quota"], runner=runner, cwd=Path("/tmp"))
    out = capsys.readouterr().out
    assert rc == 0
    assert "no rate_limits reported" in out


def test_run_agent_prints_result_text(capsys: pytest.CaptureFixture[str]) -> None:
    runner = _runner_returning({"is_error": False, "result": "decomposed"})
    rc = main(
        ["run-agent", "--agent", "cto", "--model", "m", "--prompt", "go"],
        runner=runner,
        cwd=Path("/tmp"),
    )
    assert rc == 0
    assert "decomposed" in capsys.readouterr().out


def test_run_agent_returns_error_code_on_failure(capsys: pytest.CaptureFixture[str]) -> None:
    runner = _runner_returning({"is_error": True, "result": "nope"})
    rc = main(
        ["run-agent", "--agent", "cto", "--model", "m", "--prompt", "go"],
        runner=runner,
        cwd=Path("/tmp"),
    )
    assert rc == 1
    assert "[error]" in capsys.readouterr().out


def _stream_json(*, is_error: bool, result: str) -> str:
    """Render a single stream-json ``result`` line (the real runner contract)."""
    event = {"type": "result", "is_error": is_error, "result": result}
    return json.dumps(event) + "\n"


def test_doctor_subcommand_green_returns_zero(capsys: pytest.CaptureFixture[str]) -> None:
    def fake(
        argv: list[str], *, input: str = "", **kw: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            argv, 0, _stream_json(is_error=False, result="pong"), ""
        )

    rc = main(["doctor"], runner=AgentRunner(run_fn=fake), cwd=Path("/tmp"))
    out = capsys.readouterr().out
    assert rc == 0
    assert "OK" in out and "claude" in out


def test_doctor_subcommand_red_returns_nonzero(capsys: pytest.CaptureFixture[str]) -> None:
    def fake(
        argv: list[str], *, input: str = "", **kw: object
    ) -> subprocess.CompletedProcess[str]:
        bad = "atlassian" in input
        body = _stream_json(is_error=bad, result="x")
        return subprocess.CompletedProcess(argv, 1 if bad else 0, body, "")

    rc = main(["doctor"], runner=AgentRunner(run_fn=fake), cwd=Path("/tmp"))
    assert rc == 1
    assert "DOWN" in capsys.readouterr().out


def test_serve_webhook_subcommand_invokes_serve_fn() -> None:
    from autopilot.webhook import WebhookServer

    captured: dict[str, object] = {}

    def serve_fn(server: object, port: int) -> None:
        captured["server"] = server
        captured["port"] = port

    rc = main(
        ["serve-webhook", "--secret", "s3cr3t", "--port", "9001"],
        cwd=Path("/tmp"),
        serve_fn=serve_fn,
    )
    assert rc == 0
    assert isinstance(captured["server"], WebhookServer)
    assert captured["port"] == 9001


def test_autopilot_subcommand_runs_pipeline_to_done(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    from autopilot.config import Caps
    from autopilot.graph.context import GitOps, PipelineContext
    from autopilot.plugins.base import PipelineStatus, Task
    from autopilot.plugins.stubs import (
        FakeForge,
        FakeQualityGate,
        InMemoryTracker,
        RecordingNotifier,
    )

    captured: dict[str, InMemoryTracker] = {}

    def context_factory(ticket: str, cwd: Path, runner: object) -> PipelineContext:
        tracker = InMemoryTracker(
            issues={ticket: {}},
            tasks={ticket: [Task("i", "be", (), "do")]},
        )
        captured["tracker"] = tracker
        return PipelineContext(
            runner=runner,  # type: ignore[arg-type]
            forge=FakeForge(pipeline_states=[PipelineStatus("success", "u")]),
            tracker=tracker,
            gate=FakeQualityGate(results=[(True, "green")]),
            notifier=RecordingNotifier(),
            caps=Caps(),
            phases={"implement": "s", "review": "o", "fix": "s"},
            git=GitOps(
                create_worktree=lambda b, t: tmp_path / t,
                commit=lambda wt, m: None,
                current_diff=lambda wt: "",
            ),
            mcp_config=None,
        )

    def green_doctor_runner() -> AgentRunner:
        return AgentRunner(
            run_fn=lambda a, **k: subprocess.CompletedProcess(
                a, 0, _stream_json(is_error=False, result="pong"), ""
            )
        )

    rc = main(
        ["autopilot", "https://jira/browse/PROJ-1"],
        runner=green_doctor_runner(),
        cwd=tmp_path,
        context_factory=context_factory,
        state_db=tmp_path / "s.sqlite",
    )
    assert rc == 0
    assert ("PROJ-1", "Ready to Deploy") in captured["tracker"].transitions
