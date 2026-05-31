# Minor-change action — design

**Status:** Draft
**Date:** 2026-04-29
**Owner:** Stepan AI core team
**Repo:** `stepan-ai`

## Problem

The framework's existing stepan actions (`feature design`, `feature explore`, `feature propose`, `feature build`, `document`, `feature finish`) are tuned for full feature work. They require a feature folder with `proposal.md`, `feature.md`, `design.md`, decomposed task files, and per-repo worktrees. The CEO and CTO agents are written to "cover every possible scenario", which is correct for features but heavy for small fixes (typos, one-line behavior tweaks, tiny enhancements).

Today, applying a minor fix through the framework forces the user to:

1. Pick a feature slug.
2. Run `feature start --slug ... --repos ...`.
3. Run `design` so the CEO+CTO produce three Markdown documents.
4. Wait while the CTO decomposes a one-line change into tasks.
5. Optionally create worktrees.
6. Run `build`.
7. Run `feature finish --document`.
8. Clean up worktrees.

For a typo this is absurd. The user wants a single command that drops them into a tight conversation with a routing CTO, lets the CTO dispatch a specialist, and exits with the change made and an optional vault note. No feature folder, no task files, no worktrees.

## Goals

- Add `stepan minor-change` as a first-class CLI action.
- Reuse existing infrastructure: specialist agents, MCP profiles, plugin directives, sessions/ transcripts, docs-librarian.
- Stay honest about scope: when a "minor" change turns out to be a real feature, offer in-session escalation rather than silently building it as a minor change.

## Non-goals

- Not replacing the heavy `design` flow. Real features still go through CEO + CTO + design.md + tasks.
- Not creating new specialist agents.
- Not adding worktree management to the minor flow.
- Not auto-committing or auto-pushing. Specialist edits land on the user's current branch; the user commits.
- Not adding a `--assignee` flag — minor-cto picks specialists.

## Design summary

A new lightweight launcher role, `minor-cto`, runs in a single interactive `claude` session. It discusses the request with the user, plans the change in conversation (no Markdown artifacts), dispatches one or more specialists via the in-session Task tool, optionally suggests vault capture, and writes a one-line entry to a monthly log file on exit.

## Architecture

```
stepan minor-change [--repos a,b] [--vault] "<request>"
        │
        ▼
  cli.py:_cmd_minor_change
        │  validates --repos, autodetects workspace from cwd
        ▼
  launcher.py:build_minor_change_plan
        │  composes system prompt from minor-cto.md + plugin directives
        │  resolves --add-dir paths
        ▼
  claude (interactive session, role = minor-cto)
        │
        │  ── Task tool ──▶ specialist (php-symfony-backend, frontend, ...)
        │  ── Task tool ──▶ specialist (next, if needed; soft cap = 3)
        │  ── Task tool ──▶ docs-librarian (only if user opts in to vault capture)
        │
        ▼
  Edit/Write tool ──▶ .ai/state/minor-changes/YYYY-MM.md (append log line)
```

### Components added

| Component | Path | Purpose |
|-----------|------|---------|
| Agent definition | `template/.claude/agents/minor-cto.md` (and project mirror) | Role prompt for the lightweight CTO |
| CLI subcommand | `orchestrator/cli.py` — `_cmd_minor_change` | User entry point |
| Launcher function | `orchestrator/launcher.py` — `build_minor_change_plan` + `MINOR_CTO_ROLE` | Builds the LaunchPlan |
| Plugin directives branch | `orchestrator/launcher.py` — `_plugin_directives` | Add `MINOR_CTO_ROLE` arm (caveman FULL) |
| Workspace autodetect helper | `orchestrator/cli.py` — `_autodetect_repo_workspace` | cwd → repo path |
| Config example | `template/.ai/config.yaml.example` | Register `minor-cto` agent |

### Components reused unchanged

- All specialist agents (`python-backend`, `frontend`, `php-symfony-backend`, `devops`, etc.).
- `docs-librarian` for optional minor-capture (in-session via Task tool, not via `build_capture_plan`).
- Session transcript machinery (`sessions/`).
- MCP design profile (`mcp.claude.json` / `mcp.lmstudio.json`).
- Existing env setup (`_build_env`).
- Repo resolution (`config.resolve_repo_names`, `config.add_dirs_for`).
- Validation helper (`config_mod.validate_feature_repos`).

### Components NOT created

- No feature folder, no `proposal.md` / `feature.md` / `design.md`.
- No task files in `tasks/`.
- No worktree management.
- No new specialist agents.
- No `Feature` object passed to the launcher (passed as `None` everywhere).

## Distribution model

| Artifact | Edit location | Effect |
|----------|---------------|--------|
| Python (`cli.py`, `launcher.py`, etc.) | `<framework-root>/orchestrator/` | User reinstalls the package locally to pick up |
| Agent file `minor-cto.md` | Both `template/.claude/agents/` (framework) **and** `<project-root>/.claude/agents/` (live project) | Live project picks it up immediately; future installs get it from the template |
| Config example | `template/.ai/config.yaml.example` only | The live project's `.ai/config.yaml` is hand-edited to register the agent |

## CLI surface

```
stepan minor-change [--repos NAMES] [--vault] [REQUEST]
```

| Argument | Purpose |
|----------|---------|
| `REQUEST` | Positional, optional. The minor change to make. If omitted, the session opens with "awaiting your direction". |
| `--repos a,b` | Comma-separated repo names from `.ai/config.yaml`. Validated via `config_mod.validate_feature_repos`. If omitted and `cwd` is inside one of the configured repos, that repo is auto-selected as the workspace. Otherwise the minor-cto asks in-session. |
| `--vault` | Enables docs-librarian prior-art lookup before planning (same semantics as in `design`/`build`). End-of-session vault capture is offered regardless of this flag — only the prior-art read is gated. |

Explicitly absent: `--feature`, `--task`, `--assignee`. By design.

## Launcher

New constant + function in `orchestrator/launcher.py`:

```python
MINOR_CTO_ROLE = "minor-cto"


def build_minor_change_plan(
    config: ProjectConfig,
    *,
    user_message: str | None = None,
    repos: list[str] | None = None,
    workspace: Path | None = None,
    vault_lookup: bool = False,
) -> LaunchPlan:
    """Stage-1-style plan for the lightweight minor-change flow.

    No Feature object, no task store, no worktree. Spawns the
    minor-cto subagent which handles routing and dispatch in-chat.
    """
```

The function mirrors `build_plan`/`build_design_plan`:

- Loads agent config for `MINOR_CTO_ROLE`. Raises if `agent.is_design` is false (so the design MCP profile applies).
- Composes system prompt via existing `_compose_system_prompt(config, MINOR_CTO_ROLE)`.
- Uses `config.mcp_design`.
- `cwd = config.root` (so `.claude/agents/` and `.claude/skills/` are discovered).
- `workspace` defaults to the agent's primary repo path; CLI handler may pass a cwd-detected workspace instead.
- `extra_dirs = config.add_dirs_for(agent, workspace=workspace, feature_repos=repos or [])`.
- `feature=None` on the returned `LaunchPlan`.

Companion helper `_minor_change_user_message` returns the initial user message:

```
# minor-cto session — project <project>

Framework root (your shell cwd): <root>
Workspace (primary code location): <workspace>
Your shell cwd is the framework root so Claude Code can discover .claude/agents/ and .claude/skills/. Use absolute paths or `cd` into the Workspace (or any of the repos below) for code-touching tool calls.

<vault directive — reuse _vault_lookup_directive>

Available repos for this minor change (read/edit access via --add-dir):
  - <name>: <path>
  - ...

Log file: .ai/state/minor-changes/YYYY-MM.md
(Append a one-line entry at end of session — see your role prompt for format.)

## Mode
This is a minor-change session. You are the minor-cto. No feature folder, no design.md, no task files. Plan in conversation, dispatch specialists via Task, optionally capture to vault at the end. Soft cap: 3 specialist dispatches; if you need a 4th, offer escalation to `stepan feature design <slug>`.

## Request
<user_message or "Awaiting your direction.">
```

`_plugin_directives` gains a `MINOR_CTO_ROLE` arm. Caveman intensity = **full** (matches build mode — minor-cto does hands-on work, not exploratory design).

## CLI handler

In `orchestrator/cli.py`:

```python
def _cmd_minor_change(args: argparse.Namespace) -> int:
    cfg = _load(args)
    repos: list[str] = []
    if args.repos:
        names = [n.strip() for n in args.repos.split(",") if n.strip()]
        repos = config_mod.validate_feature_repos(cfg, names)
    workspace = _autodetect_repo_workspace(cfg)
    plan = launcher.build_minor_change_plan(
        cfg,
        user_message=args.request,
        repos=repos,
        workspace=workspace,
        vault_lookup=args.vault,
    )
    return launcher.run(plan)


def _autodetect_repo_workspace(cfg: ProjectConfig) -> Path | None:
    """Return repo path if cwd is inside one of cfg's repos, else None."""
    cwd = Path.cwd().resolve()
    for _name, path in cfg.all_repos():
        try:
            cwd.relative_to(path.resolve())
            return path
        except ValueError:
            continue
    return None
```

Argparse setup mirrors `_add_design_subparsers`. Wired in `_build_parser` alongside the `design`/`build`/etc. subcommands.

If `cfg` does not already expose iteration over all configured repos, add a small `all_repos()` method to `ProjectConfig` that returns `[(name, path), ...]`.

## Agent prompt (`minor-cto.md`)

Frontmatter:

```yaml
---
name: minor-cto
description: Lightweight launcher for small fixes. Discusses the request, plans in-session, dispatches one or more specialists via the Task tool, optionally captures to vault, writes one-line log entry. Bypasses feature folder / design.md / task files.
model: sonnet
tools: Read, Write, Edit, Glob, Grep, Bash, Task, LSP, mcp__plugin_context7_context7__*, mcp__context7__*
mcpServers: context7
---
```

(Tool / MCP set kept tight on purpose. No Slack, Atlassian, Sentry, or Playwright — minor changes don't need them. If a particular minor change does, the user can override in dialogue or escalate to design.)

Body sections:

1. **Role.** "You are the minor-change CTO. You handle small fixes and quick changes that don't justify the full feature flow. You discuss the request with the user, plan in-session (no design.md, no task files), dispatch specialists via the Task tool, and capture nothing on disk except an optional vault note and a one-line log entry."

2. **Hard rules.**
   - Never write `design.md`, `feature.md`, `proposal.md`, or task files.
   - Never create a feature folder.
   - Never run `git checkout`, `git branch`, `git switch`, or `git worktree add`. Edits happen in-place on whatever branch the user is currently on.
   - Soft cap: if you're about to dispatch a 4th specialist, stop and offer escalation instead.

3. **Workflow.**
   - Read the request and the workspace context. Ask short clarifying questions if needed.
   - Plan in plain conversational text. No formal artifacts.
   - For each step, announce which specialist + why, then dispatch via Task tool with `model=` set to the specialist's configured model. Use the same subagent dispatch template as the build flow (caveman directive prepended, LSP/RTK reminders).
   - After each specialist returns, summarise files changed for the user. Wait for "go" before the next step.
   - When all steps are done: judge whether the change altered behavior, public contract, domain model, or architecture. If yes, recommend vault capture. Either way, ask the user "capture to vault? y/n".
   - If yes: dispatch `docs-librarian` via the Task tool with the **minor-capture brief** below.
   - On exit (regardless of vault answer): append a log line to `.ai/state/minor-changes/YYYY-MM.md`.

4. **Escalation.** If during planning you realise this needs design / multiple repos / migrations / architectural decisions, stop and tell the user:

   > "This is bigger than minor — I can scaffold a feature folder right now and continue here in design mode, or you can exit and run `stepan feature design <slug>`. Which?"

   If they say scaffold: run `stepan feature start <slug> --repos ...` via Bash, then proceed as a design CTO would (write proposal/feature/design, decompose into tasks). If they say exit: print the command and stop.

5. **Minor-capture brief** (used verbatim when dispatching docs-librarian):

   ```
   ## COMMUNICATION: Caveman DISABLED. Write full clear prose.

   # docs-librarian — minor-change capture

   A minor change just landed. Do a focused capture, not a feature capture.

   Repos affected: <list>
   Files changed: <list>
   What changed (one paragraph): <summary>

   Steps:
   1. For each affected Bundle/Domain, append ONE CHANGELOG entry per
      Bundle to its CHANGELOG.md (skill section 6 format, most-recent
      on top). Mark these as "minor" in the entry.
   2. Update an existing overview note ONLY if the change altered the
      public surface, domain model, or a key flow. If it's a typo, log
      format change, internal refactor, or pure bug fix — skip the
      overview update entirely.
   3. Do NOT create ADRs (those are reserved for architectural
      decisions, not minor changes).
   4. Do NOT touch MOC.md or glossary.md unless the change introduced
      a brand-new top-level concept.
   5. Return a Vault report in the standard contract (Created /
      Updated / Cross-links added / Notes).
   ```

6. **Plugin directives** — same caveman/LSP/RTK block the launcher injects (the launcher takes care of this — the prompt body does not duplicate it).

## Log file

Path: `.ai/state/minor-changes/YYYY-MM.md` (one file per month).

Created on first write. Appended to in-place by minor-cto via Edit/Write at end of session. No Python helper needed — the agent owns the format.

Newest entry at the **bottom** for monotonic-append simplicity.

```markdown
# Minor changes — 2026-04

## 2026-04-29 14:32 — fix typo in invoice PDF header
- repos: <backend-repo>
- specialists: php-laravel-backend
- files: app/Pdf/HeaderRenderer.php
- vault: skipped
- session: .ai/state/sessions/<task-id>.jsonl

## 2026-04-29 16:05 — add new enum option
- repos: <backend-repo>, <microservice-repo>
- specialists: php-laravel-backend, python-backend
- files: app/.../FooTypeEnum.php, services/.../foo_types.py
- vault: captured (BackendModule CHANGELOG, Telematics overview note)
- session: .ai/state/sessions/<task-id>.jsonl
```

If the file does not exist, write `# Minor changes — YYYY-MM\n\n` header first, then the entry. The agent's prompt prescribes the exact field set.

## Config example update

`template/.ai/config.yaml.example` gains an entry under `agents:`:

```yaml
agents:
  minor-cto:
    stage: design
    model: sonnet
    repo: <primary-repo-name>     # same default as cto / ceo
    # base_url and api_key_env optional, same shape as other agents
```

Each project's `.ai/config.yaml` is hand-edited to add the same entry.

## Failure modes and behavior

| Scenario | Behavior |
|----------|----------|
| `--repos foo` and `foo` is not in `.ai/config.yaml` | `validate_feature_repos` raises, CLI prints error, exit 2 |
| `--repos` omitted, cwd not inside any known repo | `workspace=None` passed to launcher; minor-cto's primary repo is used as workspace; minor-cto asks user in-session if it's wrong |
| `minor-cto` agent missing from `.ai/config.yaml` | `config.get_agent` raises, CLI prints error, exit 2. Message tells user to register the agent. |
| `minor-cto` agent file missing from `.claude/agents/` | `_compose_system_prompt` → `read_agent_prompt` raises, wrapped as `LauncherError`. Same exit path. |
| Specialist Task call fails | Same handling as build flow — minor-cto reports the failure to the user, who decides how to proceed. |
| User Ctrl+C during session | Same as any interactive `claude` session — subprocess exits, no cleanup needed (no worktree, no half-written files). |
| Log file write fails | Minor-cto reports the failure to the user. Session has already done the real work; log is best-effort. |

## Non-changes to existing flows

The new code is strictly additive. Existing `feature`, `design`, `explore`, `propose`, `build`, `document`, `feature finish`, `tasks`, `sessions`, and `vault` commands are unchanged. The only edits to existing files:

- `orchestrator/cli.py` — new subparser + handler, optional `all_repos()` consumer.
- `orchestrator/launcher.py` — new constant, new `build_minor_change_plan`, new `_minor_change_user_message`, new arm in `_plugin_directives`.
- `orchestrator/config.py` — possibly new `all_repos()` helper on `ProjectConfig` if iteration over repos is not already exposed.
- `template/.ai/config.yaml.example` — new agent entry.
- `template/.claude/agents/minor-cto.md` — new file.

## Testing strategy

Unit tests in `tests/`:

- `test_cli.py` — `_cmd_minor_change` argparse wiring, `--repos` validation, `--vault` flag plumbing.
- `test_launcher.py` — `build_minor_change_plan` produces a `LaunchPlan` with `feature=None`, correct `extra_dirs`, correct system prompt composition (includes the minor-cto agent body and plugin directives).
- `test_launcher.py` — `_plugin_directives(MINOR_CTO_ROLE)` produces the caveman FULL block.
- `test_cli.py` — `_autodetect_repo_workspace` returns the matching repo when cwd is inside one, `None` otherwise.
- `test_config.py` — `all_repos()` (if added) returns the configured repos.

Integration: smoke-test the new CLI subcommand end-to-end against a temp project with a registered `minor-cto` agent. The actual `claude` subprocess is not exercised in CI (no API key), but argv composition is asserted.

No tests for the agent prompt content itself — that is reviewed manually like every other agent file.

## Open questions

None at design close.

## Out of scope (possible follow-ups)

- A `sessions search` filter for minor-change sessions (e.g. `--minor`).
- A `minor-changes show YYYY-MM` CLI helper to render the log file with column alignment.
- Auto-PR creation after specialist returns (`gh pr create` from minor-cto). Would require explicit user opt-in and a branching policy — not part of this design.
- A `--dry-run` mode that has minor-cto plan and explain but not dispatch. Probably not worth the complexity; user can always cancel before saying "go".
