"""Headless ``claude`` runner — the single path to an LLM in autopilot.

Mirrors the invocation shape of ``orchestrator.launcher.LaunchPlan.to_argv``
but adds the unsupervised flags (``--print``, ``--verbose``,
``--output-format stream-json``, ``--permission-mode bypassPermissions``,
``--allowedTools``) that the interactive launcher deliberately omits.
"""

from __future__ import annotations

import json
import math
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class AgentInvocation:
    """Everything needed to run one headless ``claude`` call."""

    agent: str
    prompt: str
    model: str
    system_prompt: str
    allowed_tools: list[str]
    cwd: Path
    add_dirs: list[Path] = field(default_factory=list)
    mcp_config: Path | None = None


def build_argv(inv: AgentInvocation, *, claude_bin: str = "claude") -> list[str]:
    """Render the headless ``claude`` CLI invocation for ``inv``.

    The prompt is NOT appended here; callers must pass it via stdin so that
    ``--allowedTools`` does not consume it as another tool value (the flag
    is greedy and treats trailing positionals as tool entries).
    """
    argv = [
        claude_bin,
        "--print",
        "--verbose",
        "--output-format",
        "stream-json",
        "--permission-mode",
        "bypassPermissions",
        "--model",
        inv.model,
        "--append-system-prompt",
        inv.system_prompt,
        "--allowedTools",
        ",".join(inv.allowed_tools),
    ]
    for extra in inv.add_dirs:
        argv += ["--add-dir", str(extra)]
    if inv.mcp_config is not None and inv.mcp_config.is_file():
        argv += ["--mcp-config", str(inv.mcp_config), "--strict-mcp-config"]
    return argv


@dataclass(frozen=True)
class QuotaSnapshot:
    """A reading of the Claude.ai subscription rate-limit window.

    Built from the ``rate_limit_info`` payload of a ``rate_limit_event`` in
    ``claude``'s ``stream-json`` output. The plain ``json`` result does NOT
    carry it. ``allowed`` is True while the window still permits calls;
    ``resets_at`` is when it rolls over.
    """

    status: str
    rate_limit_type: str
    resets_at: datetime | None

    @property
    def allowed(self) -> bool:
        """True while the window still permits calls."""
        return self.status == "allowed"

    def is_exhausted(self) -> bool:
        """True when the window no longer permits calls (any non-allowed status)."""
        return self.status != "allowed"

    @classmethod
    def from_rate_limit_info(cls, info: Mapping[str, object] | None) -> QuotaSnapshot | None:
        """Parse a ``rate_limit_info`` mapping; ``None`` if absent or shapeless."""
        if not info:
            return None
        status = info.get("status")
        if not isinstance(status, str):
            return None
        rate_limit_type = info.get("rateLimitType")
        return cls(
            status=status,
            rate_limit_type=rate_limit_type if isinstance(rate_limit_type, str) else "",
            resets_at=_parse_epoch(info.get("resetsAt")),
        )


def _parse_epoch(value: object) -> datetime | None:
    """Parse epoch seconds into a UTC datetime, else ``None``."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, tz=UTC)
    return None


_QUOTA_LIMIT_MARKER = "usage limit reached"


def _coerce_number(value: object) -> float | None:
    """Best-effort numeric coercion; ``None`` when not a finite number."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return None
        return number if math.isfinite(number) else None
    return None


@dataclass(frozen=True)
class RunResult:
    """Outcome of one headless ``claude`` call.

    ``ok`` is True only on a clean, parseable, non-error result. ``quota``
    is the 5-hour snapshot when the CLI reported one. ``quota_limit_hit``
    is True when the hard usage-limit marker was seen, signalling the
    governor to pause until reset.
    """

    ok: bool
    text: str
    num_turns: int
    total_cost_usd: float
    quota: QuotaSnapshot | None
    quota_limit_hit: bool
    raw_stdout: str
    raw_stderr: str
    returncode: int


RunFn = Callable[..., "subprocess.CompletedProcess[str]"]


@runtime_checkable
class AgentBackend(Protocol):
    """The one structural runner contract — a single ``run`` method.

    This is the canonical seam every consumer types against instead of
    redefining its own private runner Protocol, and the pluggable LLM-backend
    selection point (Task 54, spec §17 "single adapter swap"):

    * **Selection role** — ``config.yaml backend: claude|codex`` picks the
      concrete class (:class:`AgentRunner` /
      :class:`~autopilot.codex_runner.CodexAgentRunner`) at one construction
      site in :func:`autopilot.backend.select_backend`.
    * **Consumer role** — :class:`~autopilot.graph.context.PipelineContext`
      (``ctx.runner``), :class:`~autopilot.governor.governed_runner.GovernedRunner`,
      :func:`~autopilot.governor.retry.run_with_retry`, and the review nodes all
      pull a value of this type. Both the bare :class:`AgentRunner` and the
      budget-leashed ``GovernedRunner`` satisfy it, so a caller never knows
      whether a governor is bracketing its calls.

    ``runtime_checkable`` so selection tests can assert conformance with
    ``isinstance``; ``mypy --strict`` proves it statically.
    """

    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        """Execute one agent invocation and return its :class:`RunResult`."""
        ...


# Consumer-side alias for the same contract. The two names document the two
# roles (``AgentBackend`` = the selectable LLM backend; ``AgentRunnerLike`` =
# any value a node/governor calls ``run`` on) while collapsing what used to be
# two structurally identical Protocol definitions onto one canonical seam.
AgentRunnerLike = AgentBackend


class AgentRunner:
    """Runs headless ``claude`` calls and parses their JSON result.

    ``run_fn`` defaults to :func:`subprocess.run` and is injectable so
    tests never spawn a real process.
    """

    def __init__(
        self, *, claude_bin: str = "claude", run_fn: RunFn | None = None, timeout_s: float = 3600.0
    ) -> None:
        self._claude_bin = claude_bin
        self._run_fn = run_fn or subprocess.run
        self._timeout_s = timeout_s

    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        """Execute ``inv`` and return a :class:`RunResult`, never raising."""
        argv = build_argv(inv, claude_bin=self._claude_bin)
        try:
            completed = self._run_fn(
                argv,
                input=inv.prompt,
                capture_output=True,
                text=True,
                cwd=str(inv.cwd),
                env=env,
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
        return _parse_result(completed)


class EnvBindingRunner:
    """Pre-binds a per-session ``env`` and forwards it to every wrapped ``run``.

    The single seam that injects a credential *profile* into every agent call
    without any node knowing about profiles: wrap the selected backend once with
    the per-run env (built by :func:`autopilot.profile.resolve_session_env`,
    layered over ``os.environ`` and never mutating it) and hand the wrapper to
    the pipeline as ``ctx.runner``. ``env=None`` means "inherit the ambient
    process environment", so a no-profile run behaves exactly as before.

    Mirrors :meth:`AgentRunner.run`, so it satisfies the :class:`AgentBackend`
    contract and drops in anywhere a runner is expected (doctor probes, the
    ``GovernedRunner`` it may itself wrap, every node). An explicit per-call
    ``env`` still wins, leaving the bound env as the default.
    """

    def __init__(self, *, runner: AgentRunnerLike, env: dict[str, str] | None) -> None:
        self._runner = runner
        self._env = env

    def run(self, inv: AgentInvocation, *, env: dict[str, str] | None = None) -> RunResult:
        """Run ``inv``, defaulting the subprocess env to the bound session env."""
        return self._runner.run(inv, env=env if env is not None else self._env)


def _iter_events(stdout: str) -> list[dict[str, Any]]:
    """Parse JSONL stream-json stdout into dict events, dropping unparseable lines."""
    events: list[dict[str, Any]] = []
    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            loaded = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(loaded, dict):
            events.append(loaded)
    return events


def _last_result_event(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The final ``type == "result"`` event, else ``None``."""
    for event in reversed(events):
        if event.get("type") == "result":
            return event
    return None


def _latest_quota(events: list[dict[str, Any]]) -> QuotaSnapshot | None:
    """Newest parseable ``rate_limit_info`` across all events, else ``None``."""
    snapshot: QuotaSnapshot | None = None
    for event in events:
        info = event.get("rate_limit_info")
        if isinstance(info, Mapping):
            parsed = QuotaSnapshot.from_rate_limit_info(info)
            if parsed is not None:
                snapshot = parsed
    return snapshot


def _parse_result(completed: subprocess.CompletedProcess[str]) -> RunResult:
    """Turn a finished stream-json process into a :class:`RunResult`, tolerating garbage."""
    stdout = completed.stdout or ""
    stderr = completed.stderr or ""
    limit_hit = _QUOTA_LIMIT_MARKER in stdout.lower() or _QUOTA_LIMIT_MARKER in stderr.lower()

    events = _iter_events(stdout)
    quota = _latest_quota(events)
    result_event = _last_result_event(events)

    if result_event is None:
        return RunResult(
            ok=False,
            text="",
            num_turns=0,
            total_cost_usd=0.0,
            quota=quota,
            quota_limit_hit=limit_hit,
            raw_stdout=stdout,
            raw_stderr=stderr,
            returncode=completed.returncode,
        )

    is_error = bool(result_event.get("is_error", False)) or completed.returncode != 0
    num = _coerce_number(result_event.get("num_turns"))
    cost = _coerce_number(result_event.get("total_cost_usd"))
    return RunResult(
        ok=not is_error,
        text=str(result_event.get("result", "")),
        num_turns=int(num) if num is not None else 0,
        total_cost_usd=cost if cost is not None else 0.0,
        quota=quota,
        quota_limit_hit=limit_hit,
        raw_stdout=stdout,
        raw_stderr=stderr,
        returncode=completed.returncode,
    )
