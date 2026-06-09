"""Sandbox / container exec wrapping (Task 55, spec §10).

Three config-driven modes:

* ``none`` — argv unchanged (the overnight default: Codex's native bypass /
  Claude's ``bypassPermissions`` already give an unsupervised run).
* ``codex-sandbox`` — Codex's native ``--sandbox workspace-write`` replaces the
  bypass flag (mutually exclusive; Codex-only, rejected on the Claude backend).
* ``container`` — wraps the claude/codex argv in ``docker run --rm`` with the
  worktree mounted CWD-relative (``-v <cwd>:<cwd> -w <cwd>``); no host-port maps,
  consistent with §10 per-worktree isolation.

:func:`wrap_argv` and :func:`codex_argv_for_sandbox` are pure (no exec) so they
are unit-tested without spawning containers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from autopilot.config import AutopilotConfigError


_VALID_MODES = frozenset({"none", "codex-sandbox", "container"})
_CODEX_BYPASS_FLAG = "--dangerously-bypass-approvals-and-sandbox"


@dataclass(frozen=True)
class SandboxSpec:
    """How (and whether) to isolate an agent invocation's execution."""

    mode: str
    image: str | None = None
    mounts: list[Path] = field(default_factory=list)

    def validate(self) -> None:
        """Reject an unknown ``mode``; ``container`` requires an ``image``."""
        if self.mode not in _VALID_MODES:
            raise AutopilotConfigError(
                f"unknown sandbox mode {self.mode!r} (allowed: {sorted(_VALID_MODES)})"
            )
        if self.mode == "container" and not self.image:
            raise AutopilotConfigError("sandbox mode 'container' requires an image")


def wrap_argv(argv: list[str], spec: SandboxSpec, cwd: Path) -> list[str]:
    """Wrap ``argv`` per ``spec``; pure, never spawns a process.

    ``none`` returns ``argv`` unchanged. ``codex-sandbox`` is handled inside the
    Codex runner (see :func:`codex_argv_for_sandbox`), so here it is a no-op too.
    ``container`` prepends ``docker run --rm -v <cwd>:<cwd> [-v <m>:<m> ...] -w
    <cwd> <image>`` with the worktree and any extra mounts bound CWD-relative.
    """
    spec.validate()
    if spec.mode in ("none", "codex-sandbox"):
        return argv

    cwd_str = str(cwd)
    docker: list[str] = ["docker", "run", "--rm", "-v", f"{cwd_str}:{cwd_str}"]
    for mount in spec.mounts:
        mount_str = str(mount)
        docker += ["-v", f"{mount_str}:{mount_str}"]
    docker += ["-w", cwd_str]
    if spec.image is None:  # unreachable after validate(), narrows for the type checker
        raise AutopilotConfigError("sandbox mode 'container' requires an image")
    docker.append(spec.image)
    return docker + argv


def codex_argv_for_sandbox(argv: list[str], spec: SandboxSpec) -> list[str]:
    """Apply Codex-native sandboxing to a ``codex exec`` argv.

    ``codex-sandbox`` swaps the bypass flag for ``--sandbox workspace-write``
    (mutually exclusive). Any other mode leaves the argv untouched.
    """
    if spec.mode != "codex-sandbox":
        return argv
    swapped = [a for a in argv if a != _CODEX_BYPASS_FLAG]
    swapped += ["--sandbox", "workspace-write"]
    return swapped


def validate_sandbox_for_backend(spec: SandboxSpec, *, backend: str) -> None:
    """Reject backend/mode combinations that cannot coexist.

    ``codex-sandbox`` is a Codex-only flag; pairing it with ``backend: claude``
    is a config error (spec §17).
    """
    spec.validate()
    if spec.mode == "codex-sandbox" and backend != "codex":
        raise AutopilotConfigError(
            f"sandbox mode 'codex-sandbox' is Codex-only; not valid with backend {backend!r}"
        )
