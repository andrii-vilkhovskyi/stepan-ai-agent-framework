from __future__ import annotations

import subprocess
from pathlib import Path

from autopilot.plugins.base import GateResult, QualityGate
from autopilot.plugins.python_quality_gate import PythonQualityGate


class _RecordingRun:
    """Stub for ``subprocess.run`` that records calls and returns scripted results."""

    def __init__(self, results: list[tuple[int, str, str]] | None = None) -> None:
        self._results = list(results or [])
        self.calls: list[dict[str, object]] = []

    def __call__(
        self,
        args: list[str],
        *,
        capture_output: bool = False,
        text: bool = False,
        cwd: str | None = None,
        **_: object,
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append(
            {"args": args, "cwd": cwd, "capture_output": capture_output, "text": text}
        )
        if self._results:
            rc, out, err = self._results.pop(0)
        else:
            rc, out, err = 0, "", ""
        return subprocess.CompletedProcess(args=args, returncode=rc, stdout=out, stderr=err)


def test_is_a_quality_gate() -> None:
    assert issubclass(PythonQualityGate, QualityGate)


def test_default_commands_run_in_worktree() -> None:
    run = _RecordingRun()
    gate = PythonQualityGate(repo=Path("/proj"), run_fn=run)
    result = gate.run(Path("/wt"), "PROJ-1")
    assert isinstance(result, GateResult)
    assert result.ok is True
    ran = [c["args"] for c in run.calls]
    assert ran == [
        ["python", "-m", "pytest", "-q"],
        ["ruff", "check", "."],
        ["mypy", "."],
    ]
    assert all(c["cwd"] == "/wt" for c in run.calls)


def test_custom_commands_override_defaults() -> None:
    run = _RecordingRun()
    gate = PythonQualityGate(repo=Path("/proj"), commands=["pytest", "flake8 src"], run_fn=run)
    gate.run(Path("/wt"), "T-9")
    assert [c["args"] for c in run.calls] == [["pytest"], ["flake8", "src"]]


def test_logs_aggregate_stdout_and_stderr_per_command() -> None:
    run = _RecordingRun([(0, "pytest-out", ""), (0, "", "ruff-warn"), (0, "mypy-out", "")])
    gate = PythonQualityGate(repo=Path("/proj"), run_fn=run)
    result = gate.run(Path("/wt"), "PROJ-2")
    assert "pytest-out" in result.logs
    assert "ruff-warn" in result.logs
    assert "mypy-out" in result.logs


def test_failing_command_makes_gate_fail_but_runs_all() -> None:
    run = _RecordingRun([(0, "ok", ""), (1, "", "boom"), (0, "ok", "")])
    gate = PythonQualityGate(repo=Path("/proj"), run_fn=run)
    result = gate.run(Path("/wt"), "PROJ-3")
    assert result.ok is False
    assert "boom" in result.logs
    assert len(run.calls) == 3  # later commands still execute


def test_subprocess_error_is_swallowed_into_failed_gateresult() -> None:
    def boom(*_: object, **__: object) -> subprocess.CompletedProcess[str]:
        raise OSError("ruff: command not found")

    gate = PythonQualityGate(repo=Path("/proj"), run_fn=boom)
    result = gate.run(Path("/wt"), "PROJ-4")
    assert result.ok is False
    assert "command not found" in result.logs


def test_empty_commands_yield_passing_gate() -> None:
    run = _RecordingRun()
    gate = PythonQualityGate(repo=Path("/proj"), commands=[], run_fn=run)
    result = gate.run(Path("/wt"), "PROJ-5")
    assert result.ok is True
    assert run.calls == []
