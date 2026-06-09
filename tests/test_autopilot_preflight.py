"""Tests for james doctor connection preflight."""

import json
import subprocess
from pathlib import Path
from typing import Any

from autopilot.preflight import ProbeOutcome, render_table, run_doctor
from autopilot.runner import AgentRunner


def _runner(results_by_marker: dict[str, bool]) -> AgentRunner:
    def fake(argv: list[str], *, input: str = "", **kw: Any) -> subprocess.CompletedProcess[str]:
        ok = True
        for marker, value in results_by_marker.items():
            if marker in input:
                ok = value
        event = {"type": "result", "is_error": not ok, "result": "pong"}
        body = json.dumps(event) + "\n"
        return subprocess.CompletedProcess(argv, 0 if ok else 1, body, "")

    return AgentRunner(run_fn=fake)


def test_run_doctor_all_green_returns_healthy() -> None:
    runner = _runner({"claude": True, "atlassian": True, "gitlab": True})
    report = run_doctor(runner=runner, cwd=Path("/tmp"), mcp_config=None)
    assert report.healthy is True
    assert [o.name for o in report.outcomes] == ["claude", "atlassian", "gitlab"]
    assert all(o.ok for o in report.outcomes)


def test_run_doctor_marks_down_probe_and_is_unhealthy() -> None:
    runner = _runner({"claude": True, "atlassian": False, "gitlab": True})
    report = run_doctor(runner=runner, cwd=Path("/tmp"), mcp_config=None)
    assert report.healthy is False
    down = [o for o in report.outcomes if not o.ok]
    assert [o.name for o in down] == ["atlassian"]


def test_render_table_shows_green_and_red_rows() -> None:
    outcomes = [ProbeOutcome("claude", True, "ok"), ProbeOutcome("gitlab", False, "boom")]
    table = render_table(outcomes)
    assert "claude" in table and "OK" in table
    assert "gitlab" in table and "DOWN" in table
