"""A zero-docker :class:`QualityGate` default for plain Python microservices.

Most Python projects need no isolated docker stack — their gate is just a list
of shell commands (pytest / ruff / mypy) run in the per-worktree checkout. This
gate runs each configured command in ``worktree`` and aggregates the exit codes
and captured output into a single :class:`GateResult`. It never raises: a
missing binary or any other subprocess failure becomes ``GateResult(ok=False)``.
"""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from autopilot.plugins.base import GateResult, QualityGate


RunFn = Callable[..., "subprocess.CompletedProcess[str]"]

DEFAULT_COMMANDS: tuple[str, ...] = (
    "python -m pytest -q",
    "ruff check .",
    "mypy .",
)


class PythonQualityGate(QualityGate):
    """Run a configurable list of gate commands in a worktree.

    ``run_fn`` is injected (defaults to :func:`subprocess.run`) so tests never
    spawn real processes. ``repo`` is the project root the gate belongs to; it
    is kept for parity with other plugins and future command templating, while
    the commands themselves execute with ``cwd`` set to the per-ticket worktree.
    """

    def __init__(
        self,
        *,
        repo: Path,
        commands: Sequence[str] | None = None,
        run_fn: RunFn | None = None,
    ) -> None:
        self._repo = repo
        self._commands = list(DEFAULT_COMMANDS if commands is None else commands)
        self._run_fn = run_fn or subprocess.run

    def run(self, worktree: Path, ticket: str) -> GateResult:
        """Run every gate command in ``worktree`` and capture their combined logs."""
        ok = True
        chunks: list[str] = []
        for command in self._commands:
            argv = shlex.split(command)
            chunks.append(f"$ {command}")
            try:
                completed = self._run_fn(
                    argv,
                    capture_output=True,
                    text=True,
                    cwd=str(worktree),
                )
            except OSError as exc:
                ok = False
                chunks.append(str(exc))
                continue
            chunks.append((completed.stdout or "") + (completed.stderr or ""))
            if completed.returncode != 0:
                ok = False
        return GateResult(ok=ok, logs="\n".join(chunks))
