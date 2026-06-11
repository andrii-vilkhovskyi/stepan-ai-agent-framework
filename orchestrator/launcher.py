"""Stage 1 — launch a single Claude session as the orchestrator.

The launcher does almost nothing on its own: it assembles a system prompt,
picks the design-stage MCP file, and execs ``claude`` interactively at the
project root. Once the session is alive, Claude itself does all the
orchestration via its built-in ``Task`` tool (in-session subagent dispatch).

Modes:
- ``ceo``: exploration / discovery dialogue
- ``cto``: architecture proposal / decomposition

Both modes share the same base system prompt and only differ in the role
addendum loaded from ``.ai/agents/<role>/CLAUDE.md``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .config import AgentConfig, ProjectConfig
from .features import Feature, FeatureStore


CEO_ROLE = "ceo"
CTO_ROLE = "cto"
DOCS_LIBRARIAN_ROLE = "docs-librarian"
MINOR_CTO_ROLE = "minor-cto"
DESIGN_ROLES = (CEO_ROLE, CTO_ROLE)


class LauncherError(RuntimeError):
    """Raised when a Stage 1 session cannot be started."""


@dataclass
class LaunchPlan:
    """Resolved arguments ready to be handed to ``claude``."""

    role: str
    agent: AgentConfig
    cwd: Path
    system_prompt: str
    mcp_config: Path
    initial_user_message: str
    env: dict[str, str]
    feature: Feature | None = None
    extra_dirs: list[Path] = field(default_factory=list)
    vault_lookup: bool = False
    """Whether the agent should dispatch docs-librarian for prior-art search.

    Defaults to ``False`` because the search is expensive (loads MOC,
    multiple notes, frontmatter parsing) and most sessions don't need
    grounding in prior project knowledge. Opt in with ``--vault`` on
    the CLI when the feature touches an area you've worked in before.
    Vault *writes* (capturing the result) are unaffected by this flag —
    only the prior-art read is gated.
    """

    def to_argv(self, claude_bin: str = "claude") -> list[str]:
        """Render the ``claude`` CLI invocation for this plan."""
        argv = [
            claude_bin,
            "--model",
            self.agent.model,
            "--append-system-prompt",
            self.system_prompt,
        ]
        for extra in self.extra_dirs:
            argv += ["--add-dir", str(extra)]
        if self.mcp_config.is_file():
            argv += [
                "--mcp-config",
                str(self.mcp_config),
                "--strict-mcp-config",
            ]
        else:
            sys.stderr.write(
                f"warning: MCP config not found at {self.mcp_config} — "
                "launching without MCP servers (context7, fetch, memory, ...). "
                "Re-run `stepan install` or restore the file to fix.\n"
            )
        return argv


def build_plan(
    config: ProjectConfig,
    role: str,
    *,
    user_message: str | None = None,
    feature: Feature | None = None,
    vault_lookup: bool = False,
) -> LaunchPlan:
    """Assemble a :class:`LaunchPlan` for a Stage 1 (design) role."""
    if role not in DESIGN_ROLES:
        raise LauncherError(f"unknown design role {role!r} (allowed: {DESIGN_ROLES})")
    agent = config.get_agent(role)
    if not agent.is_design:
        raise LauncherError(
            f"agent {role!r} is configured for stage {agent.stage!r}, "
            "but the launcher only handles 'design'"
        )

    system_prompt = _compose_system_prompt(config, role)
    mcp_config = config.mcp_design
    # Always launch from the framework root so Claude Code discovers
    # .claude/agents/ and .claude/skills/. The agent's primary repo,
    # any extra_repos, AND every repo declared on the active feature
    # (via `feature start --repos a,b,c`) are exposed via --add-dir.
    cwd = config.root
    workspace = config.repo_path(agent.repo)
    feature_repos = feature.repos if feature is not None else []
    extra_dirs = config.add_dirs_for(agent, workspace=workspace, feature_repos=feature_repos)

    initial = _initial_user_message(
        config, role, user_message, feature, workspace, vault_lookup=vault_lookup
    )

    return LaunchPlan(
        role=role,
        agent=agent,
        cwd=cwd,
        system_prompt=system_prompt,
        mcp_config=mcp_config,
        initial_user_message=initial,
        env=_build_env(agent),
        feature=feature,
        extra_dirs=extra_dirs,
        vault_lookup=vault_lookup,
    )


def build_design_plan(
    config: ProjectConfig,
    *,
    user_message: str | None = None,
    feature: Feature | None = None,
    vault_lookup: bool = False,
) -> LaunchPlan:
    """Assemble a Stage-1 plan that runs CEO + CTO in a single session.

    The default Stage 1 flow (``stepan feature explore`` → exit →
    ``stepan feature propose``) spawns two separate ``claude`` processes.
    Each pays the full startup + MCP init + system prompt + framework
    context cost, and the CTO has to re-derive the user's clarifications
    from the proposal docs because it never saw the actual back-and-forth.

    ``stepan feature design`` collapses both stages into one interactive
    session. The CEO is the entry point. When the user is happy with the
    proposal and scenarios, the CEO dispatches the CTO via the in-session
    ``Task`` tool. The CTO writes ``design.md`` and the task files in its
    own subagent context window — its reasoning never lands in the
    parent's tokens, only its return value does — and hands back to the
    CEO, which summarises the result for the user.

    The CEO and CTO subagent prompts contain the discipline that makes
    this work (CEO: when to escalate; CTO: how to behave when invoked
    via Task vs standalone). This function only builds the launch plan.
    """
    agent = config.get_agent(CEO_ROLE)
    if not agent.is_design:
        raise LauncherError(
            f"agent {CEO_ROLE!r} is configured for stage {agent.stage!r}, "
            "but `stepan feature design` requires a design-stage CEO"
        )

    system_prompt = _compose_system_prompt(config, CEO_ROLE)
    mcp_config = config.mcp_design
    cwd = config.root
    workspace = config.repo_path(agent.repo)
    feature_repos = feature.repos if feature is not None else []
    extra_dirs = config.add_dirs_for(agent, workspace=workspace, feature_repos=feature_repos)

    initial = _design_user_message(
        config, user_message, feature, workspace, vault_lookup=vault_lookup
    )

    return LaunchPlan(
        role=CEO_ROLE,
        agent=agent,
        cwd=cwd,
        system_prompt=system_prompt,
        mcp_config=mcp_config,
        initial_user_message=initial,
        env=_build_env(agent),
        feature=feature,
        extra_dirs=extra_dirs,
        vault_lookup=vault_lookup,
    )


def build_implement_plan(
    config: ProjectConfig,
    feature: Feature,
    tasks: list[tuple[str, str, str, str]],
    *,
    vault_lookup: bool = False,
) -> LaunchPlan:
    """Assemble a :class:`LaunchPlan` for the ``stepan feature build`` flow.

    Spawns the CTO in an interactive session. The CTO dispatches each
    ready task's assigned specialist subagent via the in-session ``Task``
    tool, one at a time, with the user in the loop after every dispatch.
    No ``--print``, no ``--permission-mode bypassPermissions``, no
    unsupervised execution.

    ``tasks`` is a list of ``(task_id, assignee, title, model)`` tuples
    from :func:`task_selector.select_tasks`, pre-resolved by the CLI
    handler. The ``model`` field is the model configured for the
    assignee agent — the CTO must pass it via ``model=`` when
    dispatching so the specialist runs on its own model, not the CTO's.
    """
    agent = config.get_agent(CTO_ROLE)
    if not agent.is_design:
        raise LauncherError(
            f"agent {CTO_ROLE!r} is configured for stage {agent.stage!r}, "
            "but `stepan feature build` requires a design-stage CTO"
        )

    system_prompt = _compose_system_prompt(config, CTO_ROLE, is_build=True)
    mcp_config = config.mcp_design
    cwd = config.root
    workspace = config.repo_path(agent.repo)
    extra_dirs = config.add_dirs_for(agent, workspace=workspace, feature_repos=feature.repos)

    initial = _build_user_message(config, feature, tasks, workspace, vault_lookup=vault_lookup)

    return LaunchPlan(
        role=CTO_ROLE,
        agent=agent,
        cwd=cwd,
        system_prompt=system_prompt,
        mcp_config=mcp_config,
        initial_user_message=initial,
        env=_build_env(agent),
        feature=feature,
        extra_dirs=extra_dirs,
        vault_lookup=vault_lookup,
    )


def build_document_plan(
    config: ProjectConfig,
    code_path: Path,
    *,
    feature: Feature | None = None,
    vault_lookup: bool = False,
) -> LaunchPlan:
    """Assemble a :class:`LaunchPlan` for the ``stepan document`` flow.

    Spawns the CTO subagent with a user message that points at
    ``code_path`` and references the ``document-code-section`` skill. The
    CTO drives a CTO → CEO → docs-librarian chain via the in-session
    Task tool; this function does not orchestrate that itself, it just
    sets up the entry point.

    ``code_path`` must already be resolved to an absolute path that
    exists on disk — :func:`resolve_document_target` does that lookup.
    """
    agent = config.get_agent(CTO_ROLE)
    if not agent.is_design:
        raise LauncherError(
            f"agent {CTO_ROLE!r} is configured for stage {agent.stage!r}, "
            "but `stepan document` requires a design-stage CTO"
        )

    system_prompt = _compose_system_prompt(config, CTO_ROLE)
    mcp_config = config.mcp_design
    cwd = config.root

    # The workspace is the directory containing the code being documented.
    # That directory is exposed via --add-dir if it's outside the framework
    # root, so the CTO has read access to the code without needing to cd.
    workspace = code_path if code_path.is_dir() else code_path.parent
    feature_repos = feature.repos if feature is not None else []
    extra_dirs = config.add_dirs_for(agent, workspace=workspace, feature_repos=feature_repos)

    initial = _document_user_message(
        config, code_path, workspace, feature, vault_lookup=vault_lookup
    )

    return LaunchPlan(
        role=CTO_ROLE,
        agent=agent,
        cwd=cwd,
        system_prompt=system_prompt,
        mcp_config=mcp_config,
        initial_user_message=initial,
        env=_build_env(agent),
        feature=feature,
        extra_dirs=extra_dirs,
        vault_lookup=vault_lookup,
    )


def build_capture_plan(
    config: ProjectConfig,
    feature: Feature,
) -> LaunchPlan:
    """Spawn the docs-librarian to capture an approved feature into the vault.

    Used by ``stepan feature finish <slug> --document``. This is the
    **only** auto-trigger for vault writes in the standard pipeline —
    by design. Vault notes go stale the moment a review round changes
    something, so the framework captures only at the end, after the
    user has reviewed proposal, design, and implementation and
    approved the final result.

    The librarian reads the feature's three CEO/CTO docs plus the task
    list, identifies which Bundles/Domains the feature touched, and
    produces a comprehensive capture: feature/bundle overview notes,
    any ADRs that surfaced during design, CHANGELOG entries on the
    affected Bundles, and the cross-links between them. The exact
    shape of the writeup is governed by the ``obsidian-vault`` skill.

    The docs-librarian agent must be configured in ``.ai/config.yaml``
    with ``stage: design`` (so the design MCP profile applies). This is
    the only flow that bypasses the CEO/CTO entry-point pair and spawns
    the librarian directly.
    """
    agent = config.get_agent(DOCS_LIBRARIAN_ROLE)
    if not agent.is_design:
        raise LauncherError(
            f"agent {DOCS_LIBRARIAN_ROLE!r} is configured for stage "
            f"{agent.stage!r}, but `feature finish --document` requires "
            "a design-stage docs-librarian. Edit .ai/config.yaml so the "
            "docs-librarian agent has stage: design."
        )

    system_prompt = _compose_system_prompt(config, DOCS_LIBRARIAN_ROLE)
    mcp_config = config.mcp_design
    cwd = config.root
    workspace = config.repo_path(agent.repo)
    extra_dirs = config.add_dirs_for(agent, workspace=workspace, feature_repos=feature.repos)

    initial = _capture_user_message(config, feature)

    return LaunchPlan(
        role=DOCS_LIBRARIAN_ROLE,
        agent=agent,
        cwd=cwd,
        system_prompt=system_prompt,
        mcp_config=mcp_config,
        initial_user_message=initial,
        env=_build_env(agent),
        feature=feature,
        extra_dirs=extra_dirs,
    )


def build_minor_change_plan(
    config: ProjectConfig,
    *,
    user_message: str | None = None,
    repos: list[str] | None = None,
    workspace: Path | None = None,
    vault_lookup: bool = False,
) -> LaunchPlan:
    """Stage-1-style plan for the lightweight ``minor-change`` flow.

    No :class:`Feature`, no task store, no worktree. Spawns the
    ``minor-cto`` subagent which handles routing and dispatch in-chat.

    ``repos`` is a list of repo names from ``.ai/config.yaml`` (validated
    by the CLI handler). ``workspace`` is the agent's primary cwd: if the
    user invoked ``stepan minor-change`` from inside one of the
    configured repos, the CLI passes that path here; otherwise the
    agent's own ``repo`` config is used.
    """
    agent = config.get_agent(MINOR_CTO_ROLE)
    if not agent.is_design:
        raise LauncherError(
            f"agent {MINOR_CTO_ROLE!r} is configured for stage "
            f"{agent.stage!r}, but `stepan minor-change` requires "
            "a design-stage minor-cto. Edit .ai/config.yaml so the "
            "minor-cto agent has stage: design."
        )

    system_prompt = _compose_system_prompt(config, MINOR_CTO_ROLE)
    mcp_config = config.mcp_design
    cwd = config.root
    chosen_workspace = workspace if workspace is not None else config.repo_path(agent.repo)
    feature_repos = repos or []
    extra_dirs = config.add_dirs_for(
        agent, workspace=chosen_workspace, feature_repos=feature_repos
    )

    initial = _minor_change_user_message(
        config, user_message, feature_repos, chosen_workspace, vault_lookup=vault_lookup
    )

    return LaunchPlan(
        role=MINOR_CTO_ROLE,
        agent=agent,
        cwd=cwd,
        system_prompt=system_prompt,
        mcp_config=mcp_config,
        initial_user_message=initial,
        env=_build_env(agent),
        feature=None,
        extra_dirs=extra_dirs,
        vault_lookup=vault_lookup,
    )


def resolve_document_target(config: ProjectConfig, raw_path: str) -> Path:
    """Resolve a user-provided code path to an absolute path that exists.

    Resolution rules:

    1. If ``raw_path`` is absolute, use it as-is.
    2. Otherwise resolve relative to the CTO's primary repo (the first
       declared ``repos:`` entry if the CTO has no ``repo:`` set, or the
       configured one). This matches user intuition for multi-repo
       projects: ``stepan document src/Bundles/AccountingBundle``
       should land in the code repo, not in the framework root.
    3. After resolution, the path must exist.

    Raises :class:`LauncherError` with an actionable message if the path
    is missing.
    """
    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute():
        cto = config.get_agent(CTO_ROLE)
        candidate = (config.repo_path(cto.repo) / candidate).resolve()
    else:
        candidate = candidate.resolve()
    if not candidate.exists():
        raise LauncherError(
            f"code path not found: {candidate}. "
            "Pass an absolute path or one relative to the CTO's primary repo."
        )
    return candidate


def _resolve_claude_bin(claude_bin: str | None = None) -> str:
    """Resolve the ``claude`` binary, failing with an actionable message."""
    binary = claude_bin or shutil.which("claude")
    if binary is None:
        raise LauncherError(
            "claude binary not found on PATH. Install Claude Code "
            "(https://claude.com/claude-code) or pass --claude-bin."
        )
    return binary


def run(plan: LaunchPlan, *, claude_bin: str | None = None) -> int:
    """Exec the design session interactively. Returns the child exit code."""
    argv = plan.to_argv(_resolve_claude_bin(claude_bin))
    # Drop the first user message into stdin so Claude opens with it.
    proc = subprocess.run(
        argv,
        cwd=str(plan.cwd),
        env=plan.env,
        input=plan.initial_user_message,
        text=True,
        check=False,
    )
    return proc.returncode


# ----- helpers ---------------------------------------------------------


def _build_env(agent: AgentConfig) -> dict[str, str]:
    """Build the subprocess environment for a ``claude`` invocation.

    Centralises env setup that was previously duplicated across every
    ``build_*_plan()`` function.
    """
    env = os.environ.copy()
    if agent.base_url:
        env["ANTHROPIC_BASE_URL"] = agent.base_url
    if agent.api_key_env:
        token = os.environ.get(agent.api_key_env)
        if not token:
            raise LauncherError(
                f"agent {agent.name!r} declares api_key_env: {agent.api_key_env} "
                "but that variable is unset or empty. Set it in .ai/.env or the "
                "shell environment, or remove api_key_env from config.yaml."
            )
        env["ANTHROPIC_AUTH_TOKEN"] = token
    return env


def _plugin_directives(role: str, *, is_build: bool = False) -> str:
    """Return system-prompt directives for globally-enabled plugins.

    Ensures LSP, RTK, and Caveman are actively used in framework
    sessions — not just installed but enforced. These directives also
    propagate to subagents: the CTO must include them in every Task
    dispatch prompt so specialists inherit the same tool preferences.
    """
    lines = [
        "## Plugin directives (MANDATORY — propagate to subagents)",
        "",
        "These plugins are installed and MUST be actively used in this",
        "session. When dispatching subagents via the Task tool, include",
        "the LSP and RTK sections below in every dispatch prompt so",
        "specialists inherit the same tool preferences.",
        "",
        "### LSP (mandatory for all code exploration)",
        "",
        "MUST use LSP for all code exploration. Do NOT default to",
        "Read/Grep for code files — LSP is far cheaper than whole-file",
        "reads and gives you precise symbol-level navigation. Built-in,",
        "always available, no onboarding or activation needed.",
        "",
        "- `documentSymbol` — list symbols in a file (no bodies)",
        "- `workspaceSymbol` — search symbols by name across workspace",
        "- `goToDefinition` / `goToImplementation` — jump to symbol",
        "- `findReferences` — find callers/usages of a symbol",
        "- `incomingCalls` / `outgoingCalls` — trace call hierarchies",
        "- `hover` — type info and docblock at position",
        "- `rename` — rename a symbol across workspace safely",
        "",
        "Reserve Read/Grep for non-code files (YAML, Markdown, config)",
        "and cases LSP can't handle (regex across many files).",
        "",
        "### RTK (token-saving CLI proxy)",
        "",
        "A PreToolUse hook automatically rewrites Bash commands through",
        "RTK for 60-90% token savings on CLI output. To benefit from",
        "this, use Bash (not Grep/Glob) for these specific operations:",
        "",
        "- `git status`, `git diff`, `git log`, `git show`",
        "- `ls`, `find` (directory listings)",
        "- `docker compose` commands",
        "",
        "For all other file reading and searching, continue using the",
        "dedicated Read/Grep/Glob tools as normal.",
    ]

    lines.append("")
    lines.append("### Caveman (communication style)")
    lines.append("")
    if role == DOCS_LIBRARIAN_ROLE:
        lines.append(
            "DISABLED for docs-librarian. Write full, clear prose — vault "
            "notes must be readable by humans who never saw the original "
            "conversation. No caveman style in vault content."
        )
    elif is_build or role == MINOR_CTO_ROLE:
        lines.append(
            "Mode: **full**. Drop articles, fragments OK, short synonyms. "
            "All technical substance stays. Example: 'Bug in auth middleware. "
            "Token expiry check use `<` not `<=`. Fix:' — not 'Sure! I'd be "
            "happy to help you with that.'"
        )
    else:
        lines.append(
            "Mode: **lite**. Drop filler and hedging, keep articles and full "
            "sentences. Professional but tight. No 'Sure!', 'Certainly!', "
            "'I'd be happy to help'. Just state what you're doing and why."
        )

    # Subagent propagation block — CTO must copy this into dispatch prompts.
    # Caveman FIRST so it's the first thing the subagent reads.
    lines.append("")
    lines.append("### Subagent dispatch template")
    lines.append("")
    lines.append(
        "When dispatching ANY subagent via the Task tool, prepend this "
        "block AS THE VERY FIRST LINES of the dispatch prompt (before "
        "task body, before style guide, before everything):"
    )
    lines.append("")
    lines.append("```")

    # Caveman FIRST — must be the opening line subagent sees
    if role == DOCS_LIBRARIAN_ROLE:
        lines.append("## COMMUNICATION: Caveman DISABLED. Write full clear prose.")
    elif is_build or role == MINOR_CTO_ROLE:
        lines.append("## COMMUNICATION: Caveman FULL (mandatory)")
        lines.append("")
        lines.append(
            "Drop articles, fragments OK, short synonyms. All technical "
            "substance stays. Code blocks unchanged. "
            'Not: "Sure! I\'d be happy to help you with that." '
            'Yes: "Checking file." / "Bug found. Fix:"'
        )
    else:
        lines.append("## COMMUNICATION: Caveman LITE (mandatory)")
        lines.append("")
        lines.append(
            "Drop filler/hedging, keep articles and full sentences. "
            "Professional but tight. No 'Sure!', 'Certainly!', "
            "'I\\'d be happy to help'. State what you're doing and why."
        )

    lines.append("")
    lines.append("## Tool directives (mandatory)")
    lines.append("")
    lines.append(
        "**LSP**: Built-in, always available, no init needed. Use LSP "
        "(`workspaceSymbol`, `documentSymbol`, `goToDefinition`, "
        "`findReferences`, `incomingCalls`, `hover`) for ALL code "
        "exploration — never Read entire files to find a symbol."
    )
    lines.append("")
    lines.append(
        "**RTK**: Use Bash (not Grep/Glob) for: git status, git diff, "
        "git log, git show, ls, docker compose. RTK hook auto-rewrites "
        "for 60-90% token savings."
    )

    lines.append("```")

    return "\n".join(lines)


def _compose_system_prompt(config: ProjectConfig, role: str, *, is_build: bool = False) -> str:
    parts: list[str] = []
    base = config.system_prompt_path
    if base.is_file():
        parts.append(base.read_text(encoding="utf-8").rstrip())
    try:
        parts.append(config.read_agent_prompt(role))
    except Exception as exc:
        raise LauncherError(str(exc)) from exc
    if not parts:
        raise LauncherError(f"no system prompt found at {base} or {config.agent_definition(role)}")
    parts.append(_plugin_directives(role, is_build=is_build))
    return "\n\n".join(parts)


def _design_user_message(
    config: ProjectConfig,
    user_message: str | None,
    feature: Feature | None,
    workspace: Path,
    *,
    vault_lookup: bool,
) -> str:
    lines = [
        f"# CEO design session — project {config.project}",
        "",
        f"Framework root (your shell cwd): {config.root}",
        f"Workspace (primary code location): {workspace}",
        (
            "Your shell cwd is the framework root so Claude Code can "
            "discover .claude/agents/ and .claude/skills/. Use absolute "
            "paths or `cd` into the Workspace (or any of the repos below) "
            "for code-touching tool calls."
        ),
        "",
        _vault_lookup_directive(vault_lookup),
    ]
    feature_repo_pairs = config.resolve_repo_names(feature.repos) if feature is not None else []
    if feature_repo_pairs:
        lines.append("")
        lines.append("Available repos for this feature (read/edit access via --add-dir):")
        for name, path in feature_repo_pairs:
            lines.append(f"  - {name}: {path}")
    lines.append("")
    if feature is not None:
        store = feature.task_store()
        lines.append(f"Feature: {feature.slug}")
        lines.append(f"  proposal:  {feature.proposal_md}  (CEO: case for change)")
        lines.append(f"  scenarios: {feature.feature_md}   (CEO: behavioral target)")
        lines.append(f"  design:    {feature.design_md}    (CTO: technical approach)")
        lines.append(f"  tasks dir: {feature.tasks_dir}")
        lines.append(f"  task summary: {store.summary() if store.exists else 'no tasks yet'}")
        for name, path in feature.existing_worktrees():
            lines.append(f"  worktree ({name}): {path}")
    else:
        feat_store = FeatureStore(config.root)
        feats = feat_store.list() if feat_store.exists else []
        lines.append(
            f"Features in flight: {', '.join(f.slug for f in feats) if feats else 'none yet'}"
        )
        lines.append(f"Features dir: {config.features_dir}")
    if config.context and config.context.is_file():
        lines.append(f"Project context: {config.context}")
    lines.append("")
    lines.append("## Mode")
    lines.append(
        "This is a unified design session: you are the CEO entry point and "
        "you can dispatch the CTO subagent (and any specialist research "
        "subagents) inline via the `Task` tool. The user will iterate with "
        "you on the proposal and scenarios. When they are happy with both, "
        "dispatch the `cto` subagent via the `Task` tool to write "
        "`design.md` and the implementation task files — the CTO writes in "
        "its own context window so its reasoning does not land in this "
        "session's tokens, only its return value does. Then summarise the "
        "CTO's result for the user and ask if they want to iterate further "
        "or are ready to run `stepan feature build <slug>`."
    )
    lines.append("")
    if user_message:
        lines.append("## Request")
        lines.append(user_message.strip())
    else:
        lines.append("Awaiting your direction.")
    return "\n".join(lines) + "\n"


def _build_user_message(
    config: ProjectConfig,
    feature: Feature,
    tasks: list[tuple[str, str, str, str]],
    workspace: Path,
    *,
    vault_lookup: bool,
) -> str:
    lines = [
        f"# CTO build session — project {config.project}, feature {feature.slug}",
        "",
        f"Framework root (your shell cwd): {config.root}",
        f"Workspace (primary code location): {workspace}",
        (
            "Your shell cwd is the framework root so Claude Code can "
            "discover .claude/agents/ and .claude/skills/. Use absolute "
            "paths or `cd` into the Workspace for code-touching tool calls."
        ),
        "",
        _vault_lookup_directive(vault_lookup),
    ]
    feature_repo_pairs = config.resolve_repo_names(feature.repos)
    if feature_repo_pairs:
        lines.append("")
        lines.append("Available repos for this feature (read/edit access via --add-dir):")
        for name, path in feature_repo_pairs:
            lines.append(f"  - {name}: {path}")
    lines.append("")
    lines.append(f"Feature: {feature.slug}")
    lines.append(f"  proposal:  {feature.proposal_md}  (CEO: case for change)")
    lines.append(f"  scenarios: {feature.feature_md}   (CEO: behavioral target)")
    lines.append(f"  design:    {feature.design_md}    (CTO: technical approach)")
    lines.append(f"  tasks dir: {feature.tasks_dir}")
    for name, path in feature.existing_worktrees():
        lines.append(f"  worktree ({name}): {path}")
    lines.append("")
    lines.append("## Ready tasks")
    lines.append("")
    if not tasks:
        lines.append("(no ready tasks — nothing to dispatch)")
    else:
        for i, (task_id, assignee, title, model) in enumerate(tasks, 1):
            lines.append(f'  {i}. {task_id}  @{assignee}  model={model}  "{title}"')
    lines.append("")
    lines.append("## Mode")
    lines.append(
        "This is a build session. You are the CTO. Your job is to "
        "shepherd the implementation of each ready task by dispatching "
        "the assigned specialist subagent via the `Task` tool."
    )
    lines.append("")
    lines.append("For each task, in order:")
    lines.append(
        "1. Tell the user which task you're about to dispatch and to "
        'which specialist. Wait for the user to say "go" or give '
        "you alternative instructions."
    )
    lines.append(
        "2. Dispatch the specialist subagent via the `Task` tool. Pass "
        "it: the task id, the task body (read the task file from the "
        "tasks dir), the workspace path, the design.md path, and the "
        "feature.md path. **CRITICAL — set `model=` to the value shown "
        'in the ready-tasks list above** (e.g. `model="sonnet"` or '
        '`model="opus"`). If you omit `model=`, the specialist runs '
        "on YOUR model (Opus), wasting expensive tokens on work a "
        "cheaper model handles well. The specialist's own tools and "
        "role prompt are defined in `.claude/agents/<name>.md`."
    )
    lines.append(
        "3. After the specialist returns, summarise what it did for "
        "the user: which files it created or modified, what tests it "
        "ran, any issues it encountered."
    )
    lines.append(
        "4. The user reviews and may ask you to: retry the task, fix "
        "something the specialist missed, redirect the task to a "
        "different specialist, or skip it. Honour whatever the user "
        "says before moving to the next task."
    )
    lines.append(
        "5. After the task is completed to the user's satisfaction, "
        "update the task's frontmatter `status:` to `done` by editing "
        "the task file in the tasks dir. Then announce the next task."
    )
    lines.append("")
    lines.append(
        "After all tasks are done, summarise the overall build: how "
        "many tasks succeeded, which files were changed across all "
        "tasks, and any open issues. Then tell the user they can run "
        "`stepan feature finish <slug> --document` to capture "
        "the feature into the vault and remove the worktree."
    )
    lines.append("")
    lines.append(
        "You are NOT an implementer yourself. You dispatch specialists. "
        "You do not write production code. You coordinate, summarise, "
        "and let the user steer."
    )
    return "\n".join(lines) + "\n"


def _vault_lookup_directive(vault_lookup: bool) -> str:
    """Return the explicit instruction line about vault prior-art search.

    The CEO/CTO/document-code-section prompts all check for this signal
    before deciding whether to dispatch the docs-librarian for a vault
    search. Vault writes (capturing the result) are unaffected — only
    the prior-art read is gated.
    """
    if vault_lookup:
        return (
            "Vault prior-art lookup: ENABLED. Before drafting, dispatch "
            "the docs-librarian via the Task tool to search the Obsidian "
            "vault for related notes, ADRs, and prior decisions in this "
            "area. Keep the search focused — do not read every matching "
            "note, just enough to ground your work in what the project "
            "already knows."
        )
    return (
        "Vault prior-art lookup: DISABLED for this session (default). Do "
        "NOT dispatch the docs-librarian to search the vault unless I "
        "explicitly ask. Vault WRITES (capturing the result at the end) "
        "are unaffected — only the prior-art search is skipped. Re-run "
        "with --vault if you want grounding from existing notes."
    )


def _document_user_message(
    config: ProjectConfig,
    code_path: Path,
    workspace: Path,
    feature: Feature | None,
    *,
    vault_lookup: bool,
) -> str:
    lines = [
        f"# CTO session — document a code section ({config.project})",
        "",
        f"Framework root (your shell cwd): {config.root}",
        f"Workspace (where the code lives): {workspace}",
        f"Code section to document: {code_path}",
        (
            "Your shell cwd is the framework root so Claude Code can "
            "discover .claude/agents/ and .claude/skills/. Use absolute "
            "paths or `cd` into the workspace for code-touching tool calls."
        ),
        "",
        _vault_lookup_directive(vault_lookup),
    ]
    feature_repo_pairs = config.resolve_repo_names(feature.repos) if feature is not None else []
    if feature_repo_pairs:
        lines.append("")
        lines.append("Available repos for this documentation pass (--add-dir access):")
        for name, path in feature_repo_pairs:
            lines.append(f"  - {name}: {path}")
    if feature is not None:
        lines.append("")
        lines.append(f"Associated feature: {feature.slug}")
        lines.append(f"  proposal: {feature.feature_md}")
    lines.append("")
    lines.append("## Request")
    lines.append(
        f"Document the code section at `{code_path}` into the project's Obsidian knowledge vault."
    )
    lines.append("")
    lines.append(
        "Use the `document-code-section` skill for the full playbook. The "
        "short version: (1) you (the CTO) build a structured technical "
        "brief by reading the code; (2) dispatch the `ceo` subagent via "
        "the `Task` tool to synthesise a business-level description from "
        "your brief; (3) dispatch the `docs-librarian` subagent via the "
        "`Task` tool to write both into the Obsidian vault. You do not "
        "modify the code being documented and you do not write to the "
        "vault yourself — only the docs-librarian writes there."
    )
    return "\n".join(lines) + "\n"


def _capture_user_message(config: ProjectConfig, feature: Feature) -> str:
    store = feature.task_store()
    summary = store.summary() if store.exists else "no tasks recorded"
    lines = [
        f"# docs-librarian session — capture approved feature {feature.slug}",
        "",
        f"Framework root (your shell cwd): {config.root}",
        (
            "Your shell cwd is the framework root so Claude Code can discover "
            ".claude/agents/ and .claude/skills/. The Obsidian vault lives at "
            "$VAULT_PATH (loaded from .ai/.env)."
        ),
        "",
        "## Why you're being invoked",
        "",
        (
            "The user has reviewed the proposal, the design, and the "
            "implementation, and approved the final result. They are about "
            "to remove this feature's worktree. This is the canonical "
            "capture moment — the framework deliberately defers all vault "
            "writes to *now* because earlier captures go stale the moment "
            "a review round changes something. You are the only auto-write "
            "into the vault for this feature."
        ),
        "",
        "## Inputs (read-only)",
        "",
        f"Feature: {feature.slug}",
        f"  proposal:  {feature.proposal_md}",
        f"  scenarios: {feature.feature_md}",
        f"  design:    {feature.design_md}",
        f"  tasks dir: {feature.tasks_dir}",
        f"  task summary: {summary}",
    ]
    for name, path in feature.existing_worktrees():
        lines.append(f"  worktree ({name}):  {path}")
    feature_repo_pairs = config.resolve_repo_names(feature.repos)
    if feature_repo_pairs:
        lines.append("")
        lines.append("Affected repos (declared on this feature):")
        for name, path in feature_repo_pairs:
            lines.append(f"  - {name}: {path}")
    lines.append("")
    lines.append("## Request")
    lines.append(
        "Capture this approved feature into the Obsidian vault as a "
        "comprehensive set of notes. The capture should produce a "
        "coherent record that a future engineer or product person can "
        "read to understand what shipped and why."
    )
    lines.append("")
    lines.append("Steps:")
    lines.append(
        "1. Read the three CEO/CTO docs (proposal, feature, design) and "
        "the task files in the tasks dir. These are the source of truth "
        "for what shipped — they were reviewed and approved by the user "
        "before you were dispatched."
    )
    lines.append(
        "2. Identify which Bundle(s) / Domain(s) the feature touched. The "
        "design.md should make this clear; if it doesn't, look at the "
        "task files' Files of Interest sections."
    )
    lines.append(
        "3. **Search the vault first** for existing notes on the affected "
        "Bundles, the domain concepts the design introduces or changes, "
        "and any prior ADRs in this area. Update existing notes in place "
        "rather than duplicating them — duplication is the worst failure "
        "mode."
    )
    lines.append(
        "4. **Create or update the bundle/domain overview notes** for "
        "every affected Bundle/Domain. If a bundle has no overview note "
        "yet, scaffold one from the `_bundle-overview.md` template at "
        "`<vault>/templates/`. If it does, update its public surface, "
        "domain model, and key flows sections to reflect what the "
        "feature added or changed."
    )
    lines.append(
        "5. **Capture any ADRs** that surfaced in the design's "
        "Architecture decisions section. Each ADR becomes its own note "
        "from the `_adr.md` template. Number them sequentially against "
        "any existing ADRs in the vault."
    )
    lines.append(
        "6. **Append a CHANGELOG entry** to every affected Bundle's "
        "`CHANGELOG.md` per the obsidian-vault skill's section 6 format: "
        "[YYYY-MM-DD] title (feature slug), Summary, Changes "
        "(Added/Modified/Removed), Tasks, Notes touched, Migration / "
        "breaking. Most-recent entry at the TOP of the file."
    )
    lines.append(
        "7. **Update cross-links and the MOC.** Bidirectional `related:` "
        "frontmatter on every note you touched. Add new entries to "
        "`_index/MOC.md` if you introduced new top-level concepts. Add "
        "new domain terms to `_index/glossary.md`."
    )
    lines.append(
        "8. Return your work as a Vault report in the exact shape "
        "defined in your 'Return contract' section: ### Created / "
        "### Updated / ### Cross-links added / ### Notes. Each entry "
        "under Created and Updated must be an absolute vault path with "
        "a one-line description. The user will Read every listed path "
        "to verify the file exists with the claimed content — do not "
        "lie about what you wrote. If a step failed mid-way, list only "
        "what you actually wrote and put the failure under Notes."
    )
    lines.append("")
    lines.append(
        "Do NOT write to the project's source repos. The vault is your "
        "only write target. The CEO/CTO docs and task files are "
        "read-only inputs."
    )
    return "\n".join(lines) + "\n"


def _minor_change_user_message(
    config: ProjectConfig,
    user_message: str | None,
    repos: list[str],
    workspace: Path,
    *,
    vault_lookup: bool,
) -> str:
    lines = [
        f"# minor-cto session — project {config.project}",
        "",
        f"Framework root (your shell cwd): {config.root}",
        f"Workspace (primary code location): {workspace}",
        (
            "Your shell cwd is the framework root so Claude Code can "
            "discover .claude/agents/ and .claude/skills/. Use absolute "
            "paths or `cd` into the Workspace (or any of the repos below) "
            "for code-touching tool calls."
        ),
        "",
        _vault_lookup_directive(vault_lookup),
    ]
    repo_pairs = config.resolve_repo_names(repos)
    if repo_pairs:
        lines.append("")
        lines.append("Available repos for this minor change (read/edit access via --add-dir):")
        for name, path in repo_pairs:
            lines.append(f"  - {name}: {path}")
    lines.append("")
    lines.append(f"Log file: {config.root}/.ai/state/minor-changes/YYYY-MM.md")
    lines.append(
        "(Append a one-line entry at end of session — see your role "
        "prompt for the format. Use the current month for YYYY-MM. "
        "Create the file with a `# Minor changes — YYYY-MM` header if "
        "it does not yet exist.)"
    )
    lines.append("")
    lines.append("## Mode")
    lines.append(
        "This is a minor-change session. You are the minor-cto. No "
        "feature folder, no design.md, no task files. Plan in "
        "conversation, dispatch specialists via the `Task` tool, "
        "optionally capture to vault at the end. Soft cap: 3 specialist "
        "dispatches; if you need a 4th, stop and offer escalation to "
        "`stepan feature design <slug>`."
    )
    lines.append("")
    if user_message:
        lines.append("## Request")
        lines.append(user_message.strip())
    else:
        lines.append("Awaiting your direction.")
    return "\n".join(lines) + "\n"


def _initial_user_message(
    config: ProjectConfig,
    role: str,
    user_message: str | None,
    feature: Feature | None,
    workspace: Path,
    *,
    vault_lookup: bool,
) -> str:
    lines = [
        f"# {role.upper()} session — project {config.project}",
        "",
        f"Framework root (your shell cwd): {config.root}",
        f"Workspace (primary code location): {workspace}",
        (
            "Your shell cwd is the framework root so Claude Code can "
            "discover .claude/agents/ and .claude/skills/. Use absolute "
            "paths or `cd` into the Workspace (or any of the repos below) "
            "for code-touching tool calls."
        ),
        "",
        _vault_lookup_directive(vault_lookup),
    ]
    feature_repo_pairs = config.resolve_repo_names(feature.repos) if feature is not None else []
    if feature_repo_pairs:
        lines.append("")
        lines.append("Available repos for this feature (read/edit access via --add-dir):")
        for name, path in feature_repo_pairs:
            lines.append(f"  - {name}: {path}")
    lines.append("")
    if feature is not None:
        store = feature.task_store()
        lines.append(f"Feature: {feature.slug}")
        lines.append(f"  proposal:  {feature.proposal_md}  (CEO: case for change)")
        lines.append(f"  scenarios: {feature.feature_md}   (CEO: behavioral target)")
        lines.append(f"  design:    {feature.design_md}    (CTO: technical approach)")
        lines.append(f"  tasks dir: {feature.tasks_dir}")
        lines.append(f"  task summary: {store.summary() if store.exists else 'no tasks yet'}")
        for name, path in feature.existing_worktrees():
            lines.append(f"  worktree ({name}): {path}")
    else:
        feat_store = FeatureStore(config.root)
        feats = feat_store.list() if feat_store.exists else []
        lines.append(
            f"Features in flight: {', '.join(f.slug for f in feats) if feats else 'none yet'}"
        )
        lines.append(f"Features dir: {config.features_dir}")
    if config.context and config.context.is_file():
        lines.append(f"Project context: {config.context}")
    lines.append("")
    if user_message:
        lines.append("## Request")
        lines.append(user_message.strip())
    else:
        lines.append("Awaiting your direction.")
    return "\n".join(lines) + "\n"
