"""Project configuration loader.

Reads ``.ai/config.yaml`` into typed dataclasses. The config schema is
deliberately tiny:

.. code-block:: yaml

    project: my-project
    context: ./CONTEXT.md
    repos:
      backend: .
      frontend: ../my-project-frontend
    agents:
      ceo:
        stage: design
        model: claude-opus-4-7
      implementer:
        stage: implementation
        repo: backend          # primary cwd
        extra_repos:           # also visible via `claude --add-dir`
          - frontend
        model: claude-sonnet-4-6
        base_url: ${LM_STUDIO_URL}
        api_key_env: LM_STUDIO_KEY

``${ENV_VAR}`` references inside string values are expanded against the
process environment at load time.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


CONFIG_REL_PATH = Path(".ai/config.yaml")
DOTENV_REL_PATH = Path(".ai/.env")
FEATURES_REL_PATH = Path(".ai/state/features")
LEGACY_TASKS_REL_PATH = Path(".ai/state/tasks")
WORKTREES_REL_PATH = Path(".ai/worktrees")
SESSIONS_REL_PATH = Path(".ai/state/sessions")
SHARED_REL_PATH = Path(".ai/shared")
AGENTS_REL_PATH = Path(".claude/agents")
MCP_DESIGN_REL = Path(".ai/mcp.claude.json")
MCP_IMPL_REL = Path(".ai/mcp.lmstudio.json")

# Matches a YAML frontmatter block at the start of a file: ``---\n...\n---\n``.
_FRONTMATTER_RE = re.compile(
    r"\A---\s*\n(?P<fm>.*?)\n---\s*\n?(?P<body>.*)\Z",
    re.DOTALL,
)

DESIGN_STAGE = "design"
IMPLEMENTATION_STAGE = "implementation"
STAGES = frozenset({DESIGN_STAGE, IMPLEMENTATION_STAGE})

_ENV_RE = re.compile(r"\$\{([A-Z0-9_]+)\}")

# Matches a single ``KEY=value`` line in a .env file. Tolerates ``export KEY=value``,
# whitespace around ``=``, and surrounding single or double quotes on the value.
# Lines that don't match this pattern (blank lines, ``# comments``) are skipped.
_DOTENV_LINE_RE = re.compile(
    r"""
    ^\s*
    (?:export\s+)?
    (?P<key>[A-Za-z_][A-Za-z0-9_]*)
    \s*=\s*
    (?P<value>.*?)
    \s*$
    """,
    re.VERBOSE,
)


class ConfigError(ValueError):
    """Raised on missing or malformed configuration."""


@dataclass
class AgentConfig:
    """Per-agent settings drawn from ``agents:`` in config.yaml."""

    name: str
    stage: str
    model: str
    repo: str | None = None
    extra_repos: list[str] = field(default_factory=list)
    base_url: str | None = None
    api_key_env: str | None = None

    @property
    def is_design(self) -> bool:
        """True if this agent runs in the design (Stage 1) loop."""
        return self.stage == DESIGN_STAGE

    @property
    def is_implementation(self) -> bool:
        """True if this agent runs in the implementation (Stage 2) loop."""
        return self.stage == IMPLEMENTATION_STAGE


@dataclass
class ProjectConfig:
    """Top-level project configuration."""

    project: str
    root: Path
    repos: dict[str, Path] = field(default_factory=dict)
    agents: dict[str, AgentConfig] = field(default_factory=dict)
    context: Path | None = None

    # ---- derived paths ------------------------------------------------

    @property
    def ai_dir(self) -> Path:
        """``<root>/.ai`` — the framework's per-project state directory."""
        return self.root / ".ai"

    @property
    def features_dir(self) -> Path:
        """Directory holding one subfolder per feature."""
        return self.root / FEATURES_REL_PATH

    @property
    def legacy_tasks_dir(self) -> Path:
        """Pre-feature ``.ai/state/tasks/`` path; only used for cutover."""
        return self.root / LEGACY_TASKS_REL_PATH

    @property
    def worktrees_dir(self) -> Path:
        """Parent directory for per-feature git worktrees."""
        return self.root / WORKTREES_REL_PATH

    @property
    def sessions_dir(self) -> Path:
        """Directory where launcher writes per-session transcripts."""
        return self.root / SESSIONS_REL_PATH

    @property
    def shared_dir(self) -> Path:
        """Cross-agent shared assets (system prompt, rules, templates)."""
        return self.root / SHARED_REL_PATH

    @property
    def agents_dir(self) -> Path:
        """Claude Code subagents directory (``<root>/.claude/agents``)."""
        return self.root / AGENTS_REL_PATH

    @property
    def mcp_design(self) -> Path:
        """MCP profile used by Stage 1 (design loop) agents."""
        return self.root / MCP_DESIGN_REL

    @property
    def mcp_implementation(self) -> Path:
        """MCP profile used by Stage 2 (implementation) agents."""
        return self.root / MCP_IMPL_REL

    @property
    def system_prompt_path(self) -> Path:
        """Shared system prompt prepended to every Claude session."""
        return self.shared_dir / "system-prompt.md"

    # ---- helpers ------------------------------------------------------

    def repo_path(self, name: str | None) -> Path:
        """Resolve a configured repo by name, defaulting to the project root."""
        if not self.repos:
            return self.root
        if name is None:
            first = next(iter(self.repos.values()))
            return first
        if name not in self.repos:
            raise ConfigError(f"repo {name!r} not declared in repos: (have {list(self.repos)})")
        return self.repos[name]

    def get_agent(self, name: str) -> AgentConfig:
        """Look up an agent config by name, raising :class:`ConfigError` if absent."""
        if name not in self.agents:
            raise ConfigError(f"agent {name!r} not configured (have {list(self.agents)})")
        return self.agents[name]

    def agent_definition(self, name: str) -> Path:
        """Path to ``<root>/.claude/agents/<name>.md``."""
        return self.agents_dir / f"{name}.md"

    def read_agent_prompt(self, name: str) -> str:
        """Return the body of an agent's subagent file (frontmatter stripped).

        The framework stores each agent as a Claude Code subagent file at
        ``.claude/agents/<name>.md``. The YAML frontmatter is consumed by
        Claude Code itself for in-session ``Task`` dispatch; the markdown
        body is the role prompt that Stepan injects into top-level
        sessions via ``--append-system-prompt``.
        """
        path = self.agent_definition(name)
        if not path.is_file():
            raise ConfigError(
                f"agent definition not found: {path}. Expected a Claude Code subagent file."
            )
        text = path.read_text(encoding="utf-8")
        match = _FRONTMATTER_RE.match(text)
        if match is None:
            return text.strip()
        return match.group("body").strip()

    def mcp_for(self, agent: AgentConfig) -> Path:
        """Pick the design or implementation MCP profile for ``agent``."""
        return self.mcp_implementation if agent.base_url else self.mcp_design

    def extra_repo_paths(self, agent: AgentConfig) -> list[Path]:
        """Resolve ``agent.extra_repos`` to absolute filesystem paths.

        These are passed to ``claude --add-dir`` so the agent can read and
        edit files outside its primary ``cwd``. Names are validated at config
        load time, so this method does not raise.
        """
        return [self.repos[name] for name in agent.extra_repos]

    def add_dirs_for(
        self,
        agent: AgentConfig,
        *,
        workspace: Path,
        feature_repos: Iterable[str] = (),
    ) -> list[Path]:
        """Compute the ``--add-dir`` set for an agent's spawned ``claude``.

        The framework always launches Claude with ``cwd = self.root`` so
        that ``.claude/agents/`` and ``.claude/skills/`` are reliably
        discovered. Anything the agent should *also* be able to read/edit
        — its primary workspace, every ``extra_repo``, every entry in the
        feature's ``repos:`` list — needs to be exposed via ``--add-dir``.

        Paths already inside ``self.root`` are skipped (Claude Code's
        tools can reach them by walking down from cwd) and the result is
        deduped, preserving first-occurrence order.

        ``feature_repos`` names must reference declared ``repos:``;
        validate them with :func:`validate_feature_repos` before calling.
        """
        candidates: list[Path] = [workspace, *self.extra_repo_paths(agent)]
        candidates.extend(self.repos[name] for name in feature_repos)
        out: list[Path] = []
        seen: set[Path] = set()
        for raw in candidates:
            resolved = raw.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            if _is_inside(resolved, self.root):
                continue
            out.append(resolved)
        return out

    def resolve_repo_names(self, names: Iterable[str]) -> list[tuple[str, Path]]:
        """Resolve repo names to ``(name, abspath)`` pairs in declaration order.

        Used by the launcher to render the "Available
        repos:" block in the user prompt.
        """
        return [(name, self.repos[name]) for name in names if name in self.repos]

    def all_repos(self) -> list[tuple[str, Path]]:
        """Return every configured repo as ``(name, abspath)`` pairs.

        Iteration order matches declaration order in ``repos:``. Used by
        the CLI's cwd-based workspace autodetect for ``minor-change``.
        Returns an empty list if no repos are configured.
        """
        return list(self.repos.items())


# ----- loader ----------------------------------------------------------


def load(project_root: str | os.PathLike[str]) -> ProjectConfig:
    """Load a project's ``.ai/config.yaml`` from ``project_root``.

    Walks up from ``project_root`` to find the nearest ``.ai`` directory,
    so the CLI works whether invoked from the project root or a subdirectory.
    """
    start = Path(project_root).expanduser().resolve()
    root = _find_project_root(start)
    config_path = root / CONFIG_REL_PATH
    if not config_path.is_file():
        raise ConfigError(f"no {CONFIG_REL_PATH} found at or above {start}")

    # Load .ai/.env into os.environ (gitignored secrets) before any
    # ${VAR} expansion so config.yaml and downstream MCP configs both see them.
    _apply_dotenv(root)

    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{config_path}: top-level must be a mapping")
    raw = _expand_env(raw)

    project = raw.get("project")
    if not project:
        raise ConfigError(f"{config_path}: missing required field 'project'")

    repos = _parse_repos(raw.get("repos") or {}, root, config_path)
    agents = _parse_agents(raw.get("agents") or {}, config_path, repos)

    context_value = raw.get("context")
    context = (root / context_value).resolve() if context_value else None

    cfg = ProjectConfig(
        project=str(project),
        root=root,
        repos=repos,
        agents=agents,
        context=context,
    )
    _check_legacy_tasks(cfg)
    return cfg


def _check_legacy_tasks(cfg: ProjectConfig) -> None:
    """Hard cutover: refuse to run if pre-feature flat tasks still exist.

    The framework moved from a flat ``.ai/state/tasks/`` pile to per-feature
    folders under ``.ai/state/features/<slug>/tasks/``. We require an
    explicit migration so the user has to look at and re-home their work
    instead of having it silently relocated.
    """
    legacy = cfg.legacy_tasks_dir
    if not legacy.is_dir():
        return
    survivors = [
        p for p in sorted(legacy.glob("*.md")) if p.name != ".gitkeep" and p.stat().st_size > 0
    ]
    if not survivors:
        return
    listing = "\n  ".join(p.name for p in survivors[:5])
    more = "" if len(survivors) <= 5 else f"\n  ... and {len(survivors) - 5} more"
    raise ConfigError(
        "legacy task store detected at "
        f"{legacy.relative_to(cfg.root)}/. "
        "The framework now stores tasks under "
        ".ai/state/features/<slug>/tasks/. Move each task into the "
        "appropriate feature folder (or `git rm` it) and try again.\n"
        f"  {listing}{more}"
    )


def _find_project_root(start: Path) -> Path:
    if start.is_file():
        start = start.parent
    for candidate in [start, *start.parents]:
        if (candidate / CONFIG_REL_PATH).is_file():
            return candidate
    raise ConfigError(f"no {CONFIG_REL_PATH} found at or above {start}")


def _parse_repos(raw: dict[str, Any], root: Path, config_path: Path) -> dict[str, Path]:
    if not isinstance(raw, dict):
        raise ConfigError(f"{config_path}: 'repos' must be a mapping")
    out: dict[str, Path] = {}
    for name, value in raw.items():
        if not isinstance(value, str):
            raise ConfigError(f"{config_path}: repos.{name} must be a string path")
        out[str(name)] = (root / value).resolve()
    return out


def _parse_agents(
    raw: dict[str, Any],
    config_path: Path,
    repos: dict[str, Path],
) -> dict[str, AgentConfig]:
    if not isinstance(raw, dict):
        raise ConfigError(f"{config_path}: 'agents' must be a mapping")
    out: dict[str, AgentConfig] = {}
    for name, body in raw.items():
        if not isinstance(body, dict):
            raise ConfigError(f"{config_path}: agents.{name} must be a mapping")
        stage = body.get("stage")
        if stage not in STAGES:
            raise ConfigError(
                f"{config_path}: agents.{name}.stage must be one of "
                f"{sorted(STAGES)} (got {stage!r})"
            )
        model = body.get("model")
        if not model:
            raise ConfigError(f"{config_path}: agents.{name}.model is required")

        repo = body.get("repo")
        if repo is not None and repos and repo not in repos:
            raise ConfigError(
                f"{config_path}: agents.{name}.repo={repo!r} is not declared in "
                f"repos: (have {sorted(repos)})"
            )

        extra_raw = body.get("extra_repos") or []
        if not isinstance(extra_raw, list):
            raise ConfigError(
                f"{config_path}: agents.{name}.extra_repos must be a list of repo names"
            )
        extra_repos: list[str] = []
        for entry in extra_raw:
            if not isinstance(entry, str):
                raise ConfigError(
                    f"{config_path}: agents.{name}.extra_repos entries must be strings"
                )
            if entry not in repos:
                raise ConfigError(
                    f"{config_path}: agents.{name}.extra_repos[{entry!r}] is not "
                    f"declared in repos: (have {sorted(repos)})"
                )
            if entry == repo:
                raise ConfigError(
                    f"{config_path}: agents.{name}.extra_repos[{entry!r}] duplicates "
                    f"the primary 'repo' field"
                )
            extra_repos.append(entry)

        out[str(name)] = AgentConfig(
            name=str(name),
            stage=str(stage),
            model=str(model),
            repo=repo,
            extra_repos=extra_repos,
            base_url=body.get("base_url"),
            api_key_env=body.get("api_key_env"),
        )
    return out


def _expand_env(value: Any) -> Any:  # noqa: ANN401  # walks arbitrary YAML
    """Recursively substitute ``${VAR}`` references in parsed YAML data."""
    if isinstance(value, str):
        return _ENV_RE.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    return value


def validate_feature_repos(cfg: ProjectConfig, names: Iterable[str]) -> list[str]:
    """Validate that every name references a declared repo, return them as a list.

    Raises :class:`ConfigError` listing every unknown name. Empty input
    is a no-op.
    """
    declared = set(cfg.repos)
    unknown = [name for name in names if name not in declared]
    if unknown:
        raise ConfigError(
            f"feature repos {unknown!r} are not declared in repos: (have {sorted(declared)})"
        )
    return list(names)


def _is_inside(child: Path, parent: Path) -> bool:
    """True if ``child`` resolves to ``parent`` itself or a descendant of it."""
    try:
        child.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def parse_dotenv(text: str) -> dict[str, str]:
    """Parse the contents of a ``.env`` file into a ``{key: value}`` mapping.

    Supported syntax:

    - ``KEY=value`` and ``export KEY=value``
    - Single- or double-quoted values (``KEY="value with spaces"``)
    - ``# comments`` and blank lines (skipped silently)

    No escape sequences are interpreted; values are taken verbatim after
    optional surrounding quotes are stripped. Lines that don't match the
    ``KEY=value`` shape are ignored — this matches the relaxed convention
    used by python-dotenv and ``docker --env-file``.
    """
    out: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _DOTENV_LINE_RE.match(raw_line)
        if not match:
            continue
        value = match.group("value")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        out[match.group("key")] = value
    return out


def _apply_dotenv(root: Path) -> None:
    """Load ``<root>/.ai/.env`` into ``os.environ`` (real env wins).

    Variables already present in the process environment are never
    overwritten — this lets CI/CD pipelines and shell-exported secrets take
    precedence over the file. Missing files are silently ignored.
    """
    dotenv_path = root / DOTENV_REL_PATH
    if not dotenv_path.is_file():
        return
    try:
        text = dotenv_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"could not read {dotenv_path}: {exc}") from exc
    for key, value in parse_dotenv(text).items():
        os.environ.setdefault(key, value)
