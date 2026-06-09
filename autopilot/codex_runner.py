"""Codex backend adapter — mirrors :class:`autopilot.runner.AgentRunner`.

Translates an :class:`~autopilot.runner.AgentInvocation` into a ``codex exec``
invocation (spec §17 flag mapping) and parses the result from
``--output-last-message`` rather than structured JSON, because Codex ``--json``
corrupts under active MCP (spec caveats #15250/#15451). The :class:`RunResult`
contract is identical to ``AgentRunner``: ``ok`` only on a clean, non-error
result; never raises on ``OSError``/``SubprocessError`` (``returncode`` -1).
``num_turns``/``total_cost_usd``/``quota`` are not available on Codex and stay
at their zero/``None`` defaults.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from autopilot.codex_config import materialize_codex_config
from autopilot.runner import AgentInvocation, RunFn, RunResult


if TYPE_CHECKING:
    from autopilot.sandbox import SandboxSpec


def build_codex_argv(inv: AgentInvocation, *, codex_bin: str = "codex") -> list[str]:
    """Render the headless ``codex exec`` invocation for ``inv``.

    The prompt is NOT appended; callers pass it via stdin (same greedy-arg
    avoidance as :func:`autopilot.runner.build_argv`). ``--output-last-message``
    is appended by :class:`CodexAgentRunner`, which owns the temp file path.
    """
    argv = [
        codex_bin,
        "exec",
        "--dangerously-bypass-approvals-and-sandbox",
        "-m",
        inv.model,
        "-c",
        f"developer_instructions={inv.system_prompt}",
    ]
    for extra in inv.add_dirs:
        argv += ["--add-dir", str(extra)]
    return argv


class CodexAgentRunner:
    """Runs headless ``codex exec`` calls; satisfies the ``AgentBackend`` seam.

    ``run_fn`` defaults to :func:`subprocess.run` and is injectable so tests
    never spawn a real ``codex`` binary. ``codex_home`` is the ``CODEX_HOME``
    that receives the materialized ``config.toml``; defaults to a temp dir.
    """

    def __init__(
        self,
        *,
        codex_bin: str = "codex",
        run_fn: RunFn | None = None,
        codex_home: Path | None = None,
        sandbox: SandboxSpec | None = None,
        timeout_s: float = 3600.0,
    ) -> None:
        self._codex_bin = codex_bin
        self._run_fn = run_fn or subprocess.run
        self._codex_home = codex_home
        self._sandbox = sandbox
        self._timeout_s = timeout_s

    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        """Execute ``inv`` via Codex and return a :class:`RunResult`, never raising."""
        home = self._codex_home or Path(tempfile.mkdtemp(prefix="codex-home-"))
        materialize_codex_config(inv, codex_home=home)
        # CODEX_HOME must always be injected so codex reads the materialized
        # config.toml (the MCP TOML translation) instead of ~/.codex/config.toml.
        # Nodes call run(inv) with env=None, so build the env unconditionally off
        # the parent environment and force CODEX_HOME last.
        run_env = {**os.environ, **(env or {}), "CODEX_HOME": str(home)}

        with tempfile.TemporaryDirectory(prefix="codex-msg-") as msg_dir:
            last_message = Path(msg_dir) / "last-message.txt"
            argv = build_codex_argv(inv, codex_bin=self._codex_bin)
            if self._sandbox is not None:
                from autopilot.sandbox import codex_argv_for_sandbox

                argv = codex_argv_for_sandbox(argv, self._sandbox)
            argv += ["--output-last-message", str(last_message)]
            try:
                completed = self._run_fn(
                    argv,
                    input=inv.prompt,
                    capture_output=True,
                    text=True,
                    cwd=str(inv.cwd),
                    env=run_env,
                    timeout=self._timeout_s,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                return RunResult(
                    ok=False,
                    text="",
                    num_turns=0,
                    total_cost_usd=0.0,
                    quota=None,
                    quota_limit_hit=False,
                    raw_stdout="",
                    raw_stderr=str(exc),
                    returncode=-1,
                )
            text = last_message.read_text(encoding="utf-8") if last_message.is_file() else ""

        ok = completed.returncode == 0 and bool(text)
        return RunResult(
            ok=ok,
            text=text,
            num_turns=0,
            total_cost_usd=0.0,
            quota=None,
            quota_limit_hit=False,
            raw_stdout=completed.stdout or "",
            raw_stderr=completed.stderr or "",
            returncode=completed.returncode,
        )
