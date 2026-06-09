"""``james doctor`` — verify Claude / Atlassian / GitLab connections before a run."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .runner import AgentInvocation, AgentRunnerLike


_PROBE_MODEL = "claude-haiku-4-5-20251001"

# Each probe is one bounded headless call routed through AgentRunner.
_PROBES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("claude", "ping for claude oauth check; reply pong", ()),
    (
        "atlassian",
        "call atlassian mcp atlassianUserInfo and report the account id",
        ("mcp__atlassian__atlassianUserInfo",),
    ),
    (
        "gitlab",
        "call gitlab-mr mcp whoami and report the username",
        ("mcp__gitlab-mr__whoami",),
    ),
)


@dataclass(frozen=True)
class ProbeOutcome:
    """Health result of a single connection probe."""

    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class DoctorReport:
    """Aggregate of all probe outcomes; ``healthy`` iff every probe is OK."""

    outcomes: list[ProbeOutcome]

    @property
    def healthy(self) -> bool:
        """True only when every probe passed."""
        return all(o.ok for o in self.outcomes)


def run_doctor(*, runner: AgentRunnerLike, cwd: Path, mcp_config: Path | None) -> DoctorReport:
    """Run every connection probe through ``runner`` and aggregate the result."""
    outcomes: list[ProbeOutcome] = []
    for name, prompt, tools in _PROBES:
        inv = AgentInvocation(
            agent=f"doctor-{name}",
            prompt=prompt,
            model=_PROBE_MODEL,
            system_prompt="You are a connection checker. Be terse.",
            allowed_tools=list(tools),
            cwd=cwd,
            mcp_config=mcp_config,
        )
        result = runner.run(inv)
        if result.quota_limit_hit:
            detail = "usage limit reached"
        elif result.ok:
            detail = result.text.strip()[:80] or "ok"
        else:
            detail = (result.raw_stderr or result.raw_stdout).strip()[:80] or "down"
        outcomes.append(ProbeOutcome(name=name, ok=result.ok, detail=detail))
    return DoctorReport(outcomes=outcomes)


def render_table(outcomes: list[ProbeOutcome]) -> str:
    """Render a fixed-width green/red status table."""
    rows = ["connection    status  detail", "-" * 48]
    rows.extend(f"{o.name:<13} {'OK' if o.ok else 'DOWN':<6}  {o.detail}" for o in outcomes)
    return "\n".join(rows)
