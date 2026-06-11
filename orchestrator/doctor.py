"""Preflight checks for a Stepan project — ``stepan doctor``.

Validates the environment and project wiring before a session is launched,
so failures surface as one readable report instead of a mid-session
surprise. Checks are read-only and never mutate the project.

Severity levels:
- ``error`` — the framework will not work; exit code 1.
- ``warn``  — degraded or suspicious, but launchable; exit code 0.
- ``ok``    — check passed.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import yaml

from .config import _FRONTMATTER_RE, ConfigError, ProjectConfig


# Model aliases Claude Code resolves itself; anything starting with
# ``claude-`` is assumed to be a pinned Anthropic id. Everything else is
# only suspicious for agents *without* a custom base_url.
_MODEL_ALIASES = frozenset({"opus", "sonnet", "haiku", "fable", "default", "opusplan"})


@dataclass
class Check:
    """One doctor finding."""

    name: str
    level: str  # ok | warn | error
    message: str


def run_checks(cfg: ProjectConfig) -> list[Check]:
    """Run every preflight check against a loaded project config."""
    checks: list[Check] = []
    checks.extend(_check_claude_binary())
    checks.extend(_check_agents(cfg))
    checks.extend(_check_mcp_files(cfg))
    checks.extend(_check_vault(cfg))
    checks.extend(_check_worktrees(cfg))
    return checks


def render(checks: list[Check]) -> str:
    """Render checks as a human-readable report."""
    icons = {"ok": "✓", "warn": "!", "error": "✗"}
    lines = [f"  {icons[c.level]} [{c.name}] {c.message}" for c in checks]
    errors = sum(1 for c in checks if c.level == "error")
    warns = sum(1 for c in checks if c.level == "warn")
    lines.append("")
    lines.append(f"{errors} error(s), {warns} warning(s)")
    return "\n".join(lines)


def exit_code(checks: list[Check]) -> int:
    """1 if any check errored, else 0 (warnings don't fail the run)."""
    return 1 if any(c.level == "error" for c in checks) else 0


# ----- individual checks -------------------------------------------------


def _check_claude_binary() -> list[Check]:
    binary = shutil.which("claude")
    if binary is None:
        return [
            Check(
                "claude",
                "error",
                "claude binary not found on PATH — install Claude Code "
                "(https://claude.com/claude-code)",
            )
        ]
    try:
        proc = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        version = proc.stdout.strip() or proc.stderr.strip() or "unknown version"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [Check("claude", "warn", f"claude found at {binary} but --version failed: {exc}")]
    return [Check("claude", "ok", f"{binary} ({version})")]


def _check_agents(cfg: ProjectConfig) -> list[Check]:
    checks: list[Check] = []
    skills_dir = cfg.root / ".claude" / "skills"
    for name, agent in sorted(cfg.agents.items()):
        definition = cfg.agent_definition(name)
        if not definition.is_file():
            checks.append(
                Check("agents", "error", f"agent {name!r} has no definition at {definition}")
            )
            continue
        checks.append(Check("agents", "ok", f"{name} → {definition.name}"))
        checks.extend(
            Check(
                "skills",
                "warn",
                f"agent {name!r} references skill {skill!r} but "
                f".claude/skills/{skill}/SKILL.md does not exist",
            )
            for skill in _frontmatter_skills(definition)
            if not (skills_dir / skill / "SKILL.md").is_file()
        )
        checks.extend(_check_agent_model(name, agent.model, has_base_url=bool(agent.base_url)))
    return checks


def _check_agent_model(name: str, model: str, *, has_base_url: bool) -> list[Check]:
    if has_base_url:
        # Custom providers (LM Studio, vLLM, ...) use arbitrary ids.
        return []
    if model in _MODEL_ALIASES or model.startswith("claude-"):
        return []
    return [
        Check(
            "models",
            "warn",
            f"agent {name!r} uses model {model!r} which is neither a Claude "
            f"alias ({', '.join(sorted(_MODEL_ALIASES))}) nor a claude-* id — "
            "typo, or missing base_url for a custom provider?",
        )
    ]


def _frontmatter_skills(definition: Path) -> list[str]:
    """Parse the ``skills:`` list from an agent file's YAML frontmatter."""
    match = _FRONTMATTER_RE.match(definition.read_text(encoding="utf-8"))
    if match is None:
        return []
    try:
        data = yaml.safe_load(match.group("fm")) or {}
    except yaml.YAMLError:
        return []
    raw = data.get("skills")
    if isinstance(raw, str):
        return [s.strip() for s in raw.split(",") if s.strip()]
    if isinstance(raw, list):
        return [str(s) for s in raw]
    return []


def _check_mcp_files(cfg: ProjectConfig) -> list[Check]:
    checks: list[Check] = []
    for label, path, required in (
        ("mcp-design", cfg.mcp_design, True),
        ("mcp-implementation", cfg.mcp_implementation, False),
        (".mcp.json", cfg.root / ".mcp.json", False),
    ):
        if not path.is_file():
            level = "warn" if required else "ok"
            verb = "missing" if required else "not present (optional)"
            checks.append(Check(label, level, f"{path.name} {verb}"))
            continue
        try:
            json.loads(path.read_text(encoding="utf-8"))
            checks.append(Check(label, "ok", f"{path.name} parses"))
        except json.JSONDecodeError as exc:
            checks.append(Check(label, "error", f"{path} is not valid JSON: {exc}"))
    return checks


def _check_vault(cfg: ProjectConfig) -> list[Check]:
    from .vault import VaultError, resolve_vault_path

    try:
        path = resolve_vault_path(cfg)
    except VaultError:
        return [Check("vault", "ok", "no VAULT_PATH configured (vault features disabled)")]
    if not path.is_dir():
        return [Check("vault", "warn", f"VAULT_PATH points at {path} which does not exist")]
    return [Check("vault", "ok", f"vault at {path}")]


def _check_worktrees(cfg: ProjectConfig) -> list[Check]:
    worktrees = cfg.worktrees_dir
    if not worktrees.is_dir():
        return [Check("worktrees", "ok", "no worktrees directory")]
    checks: list[Check] = []
    for entry in sorted(worktrees.iterdir()):
        if not entry.is_dir():
            continue
        feature_dir = cfg.features_dir / entry.name
        if not feature_dir.is_dir():
            checks.append(
                Check(
                    "worktrees",
                    "warn",
                    f"worktree {entry.name!r} has no matching feature folder — "
                    "orphaned? Clean up with /cleanup-feature-worktrees",
                )
            )
    if not checks:
        checks.append(Check("worktrees", "ok", "no orphaned worktrees"))
    return checks


def load_config_check(project_root: Path) -> tuple[ProjectConfig | None, list[Check]]:
    """Try loading the project config, reporting the outcome as a check."""
    from . import config as config_mod

    try:
        cfg = config_mod.load(project_root)
    except ConfigError as exc:
        return None, [Check("config", "error", str(exc))]
    return cfg, [Check("config", "ok", f"{cfg.ai_dir / 'config.yaml'} parses")]
