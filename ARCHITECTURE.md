# Architecture

Minimal multi-agent framework for shipping software with Claude. Thin Python launcher around Claude Code multi-agent capabilities. Holds subagent definitions, skills, MCP config, task store, config file — gets out of way.

## Design principles

1. **Claude orchestrates, not Python.** Single Claude session = orchestrator. Dispatches subagents in parallel via Claude Code in-session `Task` tool. Python layer only launches session and reads/writes task store.
2. **Files are source of truth.** Tasks = markdown on disk. Config = one YAML. MCP = one (or two) JSON. Subagents = markdown in `.claude/agents/`. Skills = markdown in `.claude/skills/`. No databases, no servers, no daemons. Can `cat` everything framework knows.
3. **Claude Code-native, no second source of truth.** Subagents follow exact Claude Code format (`.claude/agents/<name>.md` with YAML frontmatter). Skills follow Claude Code skill format (`.claude/skills/<slug>/SKILL.md`). Stepan reads what Claude Code reads. Customizations work in either tool.
4. **Edit in place, no overlays.** `stepan install <project>` copies framework into `<project>/.ai/` and `<project>/.claude/`. After install, edit files directly. No `.ai-overrides`, no merge logic, no precedence rules.
5. **Two stages, two backends.** Design work (CEO + CTO) runs on Claude. Implementation runs on whatever backend per agent — Claude or local model via OpenAI-compatible proxy. Handoff = markdown task files on disk, stages decoupled.
6. **Specialists, not generalists.** Stage 2 staffed by focused subagents (`php-laravel-backend`, `frontend`, `devops`, `php-test-expert`, `qa-expert`, …) each with tight `tools:` allowlist and model matched to job. No generic "implementer".
7. **Token discipline.** Base prompt small. Subagent bodies ~50–80 lines each. Skills loaded only when owning subagent spawned. Memory opt-in via skill content, not pushed into every spawn.

## Repository layout

```
.
├── orchestrator/                  # Python package — the launcher
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py                     # entry point: install / feature /
│   │                              #   explore / propose / implement /
│   │                              #   status / tasks
│   ├── config.py                  # load .ai/config.yaml + .claude/agents/*
│   ├── tasks.py                   # markdown task CRUD with YAML frontmatter
│   ├── features.py                # per-feature folders + git worktrees
│   ├── launcher.py                # Stage 1: launch one Claude session
│   ├── implementer.py             # Stage 2: launch one claude-per-task
│   ├── installer.py               # cp -r template/ → project root
│   └── logger.py                  # color-coded structured logger
│
├── template/                      # what `install` copies into a project
│   ├── .ai/
│   │   ├── config.yaml.example    # the one config file
│   │   ├── mcp.claude.json        # rich MCP set for design stage
│   │   ├── mcp.lmstudio.json      # minimal MCP set for impl stage
│   │   ├── shared/
│   │   │   ├── system-prompt.md   # base prompt every agent inherits
│   │   │   ├── rules/             # project-wide rules
│   │   │   └── templates/
│   │   │       ├── task.md        # task file template
│   │   │       └── feature.md     # feature.md skeleton
│   │   └── state/
│   │       ├── features/.gitkeep  # one folder per feature (the task DB)
│   │       ├── backlog/.gitkeep   # postponed features (design done, impl deferred)
│   │       ├── archive/.gitkeep   # completed features (date-prefixed)
│   │       └── sessions/.gitkeep  # session logs
│   │   └── worktrees/.gitkeep     # per-feature git worktrees
│   └── .claude/
│       ├── agents/                # Claude Code-native subagent files
│       │   ├── ceo.md             #   stage: design
│       │   ├── cto.md             #   stage: design
│       │   ├── docs-librarian.md  #   stage: design (haiku)
│       │   ├── php-laravel-backend.md
│       │   ├── python-backend.md
│       │   ├── frontend.md
│       │   ├── devops.md
│       │   ├── php-test-expert.md
│       │   ├── python-test-expert.md
│       │   ├── e2e-test-expert.md
│       │   ├── qa-expert.md          # read-only
│       │   ├── security-expert.md    # read-only, opus
│       │   └── performance-expert.md # read-only
│       └── skills/                # reusable how-to docs
│           ├── feature-explorer/SKILL.md
│           ├── epic-writer/SKILL.md
│           ├── arch-decision/SKILL.md
│           ├── task-decomposer/SKILL.md
│           ├── design-writer/SKILL.md
│           ├── pr-reviewer/SKILL.md
│           ├── api-builder/SKILL.md
│           ├── service-builder/SKILL.md
│           ├── model-builder/SKILL.md
│           ├── migration-runner/SKILL.md
│           ├── laravel-builder/SKILL.md
│           ├── eloquent-builder/SKILL.md
│           ├── phpunit-runner/SKILL.md
│           ├── obsidian-vault/SKILL.md
│           ├── vault-search/SKILL.md
│           └── vault-writer/SKILL.md
│
├── .claude/skills/                # repo-only: framework-engineer skills
│   ├── add-project-skill/SKILL.md #   used when working ON this repo
│   ├── author-agent-skill/SKILL.md
│   ├── change-agent-model/SKILL.md
│   ├── configure-llm-backends/SKILL.md
│   ├── create-agent/SKILL.md
│   ├── override-agent/SKILL.md
│   └── wire-mcp-server/SKILL.md
│
├── tests/                         # pytest suite
├── pyproject.toml
├── Makefile
├── README.md
└── ARCHITECTURE.md
```

After `stepan install /path/to/myproject`:

```
myproject/
├── .ai/
│   ├── config.yaml
│   ├── mcp.claude.json
│   ├── mcp.lmstudio.json
│   ├── shared/
│   ├── state/
│   │   ├── features/              # one folder per active feature
│   │   │   └── add-search/
│   │   │       ├── feature.md     # the proposal
│   │   │       ├── tasks/         # implementation tasks
│   │   │       └── notes/         # CTO scratch
│   │   ├── backlog/               # postponed features (slug-only, restorable)
│   │   ├── archive/               # completed features (YYYY-MM-DD--<slug>/)
│   │   └── sessions/              # session logs
│   └── worktrees/                 # per-feature git worktrees
│       └── add-search/            #   created by `feature start`
├── .claude/
│   ├── agents/                    # subagent definitions (Claude Code-native)
│   └── skills/                    # reusable skills
└── (your project files)
```

## Subagents

Subagents follow Claude Code native format. Each = single markdown at `.claude/agents/<name>.md`:

```markdown
---
name: php-laravel-backend
description: Use proactively for implementing Laravel backend tasks. Pass exactly one ready task id from .ai/state/tasks/.
tools: Read, Edit, Write, Bash, Grep, Glob
model: sonnet
skills: laravel-builder, eloquent-builder, api-builder, service-builder, model-builder, migration-runner
---

# Role: PHP / Laravel Backend Implementer

You implement one Laravel backend task per invocation...
```

Frontmatter fields = exactly what Claude Code understands: `name`, `description`, `tools` (allowlist), `model`, `skills` (skills subagent gets). Stepan reads body, concatenates onto base system prompt when launching `claude --print` for task assigned to that subagent.

Roster ships with four design subagents (`ceo`, `cto`, `docs-librarian`, `framework-engineer`) and ten Stage-2 specialists: seven implementers, three read-only reviewers. Reviewers (`qa-expert`, `security-expert`, `performance-expert`) declare `tools: Read, Bash, Grep, Glob` — physically cannot edit code.

`framework-engineer` = meta-role: modifies framework **inside installed project**. Authors new project-scope subagents and skills, wires MCP servers, switches agents between LLM backends. Tools scoped to `.claude/` and `.ai/` editing only — never touches application code. Makes framework self-extending: user can ask framework-engineer to add project-specific roles (`go-backend`, `rails-backend`, `mobile-engineer`, …) without leaving conversation.

## Skills

Skills follow Claude Code native format too. Each = folder under `.claude/skills/` containing `SKILL.md` with YAML frontmatter:

```markdown
---
name: api-builder
description: Use when designing or scaffolding HTTP APIs (REST or RPC). Provides templates for routing, request validation, response shapes, and error handling.
---

# API Builder Skill
...
```

Skills referenced from subagent's `skills:` field. One skill shared by multiple subagents — `api-builder` used by both `php-laravel-backend` and `python-backend`. Avoids anti-pattern of grouping skills into per-agent folders.

Framework recognises Claude Code's four skill scopes (priority high → low): enterprise, personal (`~/.claude/skills/`), project (`<project>/.claude/skills/`), plugin (`<plugin>/skills/`). Higher-priority scopes override lower ones sharing name. Framework only ships project-scope skills.

Skills for modifying framework itself (`create-agent`, `wire-mcp-server`, `change-agent-model`, `author-agent-skill`, `add-project-skill`, `configure-llm-backends`, `override-agent`) live in **both** locations: **repo root** `.claude/skills/` (for working on this repo) **and** under `template/.claude/skills/` so they ship into every installed project. Inside project, they power `framework-engineer` subagent — lets user author new project-scope agents and skills without leaving chat.

## MCP servers

Framework ships two MCP profiles:

- `.ai/mcp.claude.json` — Stage 1 (design) and Claude-backed Stage 2 agents. Contains: `context7`, `sequential-thinking`, `playwright`, `fetch`, `memory`.
- `.ai/mcp.lmstudio.json` — Stage 2 agents on local OpenAI-compatible model via `claude-code-router`. Strict subset of Claude profile (`context7`, `fetch`) — local models choke on too many tools, small surface area intentional.

Code-aware symbol navigation is provided by Claude Code's built-in `LSP` tool, not via MCP. All agents that touch code list `LSP` in their `tools:` frontmatter; no onboarding step is required.

Stepan picks one per agent in `config.mcp_for(agent)`, based on whether agent has `base_url:` set.

Every shipped MCP = project-agnostic: nothing in defaults knows about your repo, DB, or vendors. Add project-specific servers (Sentry, GitHub, Postgres, Slack, internal tooling) by editing `mcp.claude.json` directly in installed project.

Each subagent declares MCP servers it can use in `tools:` frontmatter, using `mcp__<server>` form. Adding server to JSON does **not** auto-expose to every agent — must also widen relevant agent's allowlist. Intentional: keeps read-only reviewers locked down, keeps each implementer's tool surface small.

See `template/.ai/MCP-DEFAULTS.md` for per-agent allowlist matrix and rationale per server.

## Features and tasks

Work grouped into **features**. Feature = folder under `.ai/state/features/<slug>/` bundling five things, each with distinct author and purpose:

- `proposal.md` — **CEO doc**: *case for change*. Current state, gap, goal, proposed direction, why now. Read first to understand whether feature should exist.
- `feature.md` — **CEO doc**: *behavioral spec*. Audience, success metric, numbered behavioral scenarios (BDD-style encouraged), out of scope, open questions. Contract for what behavior feature commits to.
- `design.md` — **CTO doc**: *technical approach*. Approach, components, data model, API surface, trade-offs, constraints, architecture decisions, risks, open questions. Stage 2 implementer tasks read this as primary spec.
- `feature.yaml` — optional structured-metadata sidecar. Today holds only per-feature `repos:` list (see "Per-feature repo sets"). Written automatically by `feature start --repos a,b,c`.
- `tasks/` — one markdown task per implementation unit, written by CTO.
- `notes/` — scratchpad for research CTO dispatches via in-session `Task` tool.

Three-file split (`proposal.md` + `feature.md` + `design.md`) inspired by [OpenSpec](https://github.com/fission-ai/openspec) proposal/spec/design model, adapted for this framework's two-stage flow. Split exists because:

1. **Token efficiency at implementer.** Stage 2 task spawns load `design.md` (technical contract) and `feature.md` (behavioral target). Do *not* load `proposal.md` — business framing irrelevant to focused implementation task. One big file = implementer pays for whole thing every spawn.
2. **Distinct lifecycles.** Proposals stabilise early (case for change rarely pivots once accepted). Scenarios grow as edge cases surface. Designs iterate as constraints emerge. Each file moves on own clock; coupled files pollute diffs.
3. **Distinct write windows.** CEO finishes proposal+scenarios. CTO writes design. No longer compete for same file.
4. **Distinct readers.** Product reviews proposal + feature.md. Senior engineers review design.md.

Implementer's task brief (composed by `_compose_user_prompt` in `implementer.py`) injects absolute paths to both `design.md` and `feature.md` into every Stage 2 spawn so agent knows where technical contract and behavioral target live without discovering them.

Each feature can optionally have own git worktree at `.ai/worktrees/<slug>`. `stepan feature start <slug>` creates both folder and worktree (branch = `feature/<slug>`, based on current HEAD). `stepan feature finish <slug>` removes worktree, leaves branch for user to merge.

`.ai/state/` always lives in **main checkout** so `stepan status` from anywhere sees truth. Only source files go into worktrees. Stage 2 tasks for feature run with `cwd` set to that feature's worktree — two features can run in parallel without filesystem collision.

Framework refuses to load project with legacy flat `.ai/state/tasks/*.md` from pre-features era — move each task into right feature folder (or `git rm`) before continuing.

### Feature lifecycle: active → archive vs backlog

Three terminal states for a feature folder:

| State | Path | When | Slash command |
|-------|------|------|---------------|
| **active** | `.ai/state/features/<slug>/` | being designed or implemented | (default) |
| **archived** | `.ai/state/archive/YYYY-MM-DD--<slug>/` | shipped, kept as historical record | `/archive-feature <slug>` |
| **backlogged** | `.ai/state/backlog/<slug>/` | designed/explored but implementation deferred (priority drop, blocker, vendor wait); may be revived | `/backlog-feature <slug> --reason "..."` |

Backlog uses a slug-only path (no date prefix) so `/backlog-feature <slug> --restore` is a clean reverse — the feature reappears under `features/<slug>/` and work continues. A `BACKLOG.md` marker inside the folder records when and why it was parked. Use backlog over archive whenever the work *might* come back; use archive when it definitely won't.

## The task store

Tasks = markdown files in `.ai/state/features/<slug>/tasks/`. Each task = one file with YAML frontmatter and markdown body. Obsidian-compatible.

```markdown
---
id: doc-search-001
title: Fix Sentry error in DocumentRepository
assignee: php-laravel-backend
status: ready
priority: high
stage: implementation
blocked_by: []
parent: doc-search-epic-sentry-fixes
created: 2026-04-08T19:30:00Z
updated: 2026-04-08T19:30:00Z
---

## Context
The error happens when a user uploads a document with no MIME type set...

## Acceptance criteria
- [ ] Reproduces in test
- [ ] Fix passes phpstan
- [ ] Add regression test for the empty-MIME case

## Files of interest
- src/Document/DocumentRepository.php
- src/Document/MimeTypeResolver.php

## Notes from CTO
This is related to [[doc-search-000-doctrine-upgrade]]. Use the resolver
pattern in MimeTypeResolver instead of hardcoding the fallback.
```

`assignee:` field must name subagent declared in `.ai/config.yaml` (which must match file at `.claude/agents/<name>.md`).

**Status values**: `draft`, `ready`, `in_progress`, `blocked`, `done`, `cancelled`. Framework only enforces state machine `ready → in_progress → done`. Everything else freely editable.

**Querying**: launcher scans directory and parses frontmatter on demand. For 10–500 tasks (realistic range) = milliseconds. If performance ceiling hit, `index.json` cache = 30-line addition keeping file format unchanged.

**Linking**: `[[task-id]]` wikilinks in body resolve via string match against frontmatter `id` fields. Backlinks computed on read.

**Blockers**: `blocked_by` frontmatter field = list of task IDs. Task "ready to work" iff status = `ready` AND every blocker = `done`.

## Configuration

One file per project: `.ai/config.yaml`.

```yaml
project: my-project
context: ./CONTEXT.md         # optional pointer to a project-level brief

repos:
  backend: .
  frontend: ../my-project-frontend

agents:
  ceo:
    stage: design
    model: claude-opus-4-7
  cto:
    stage: design
    model: claude-opus-4-7

  php-laravel-backend:
    stage: implementation
    repo: backend
    model: claude-sonnet-4-6
  frontend:
    stage: implementation
    repo: frontend
    model: claude-sonnet-4-6

  # An agent that needs read/edit access to both checkouts:
  fullstack:
    stage: implementation
    repo: backend           # primary cwd
    extra_repos:            # also reachable via `claude --add-dir`
      - frontend
    model: claude-sonnet-4-6

  qa-expert:
    stage: implementation
    repo: backend
    model: claude-sonnet-4-6
  security-expert:
    stage: implementation
    repo: backend
    model: claude-opus-4-7

  docs-librarian:
    stage: design
    repo: backend
    model: claude-haiku-4-5-20251001
```

Per-agent fields:

| Field          | Required | Purpose                                                                                |
|----------------|----------|----------------------------------------------------------------------------------------|
| `stage`        | yes      | `design` or `implementation` — picks MCP file and launcher                             |
| `repo`         | no       | Which repo from `repos:` map to run in (defaults to first)                             |
| `extra_repos`  | no       | Additional repos from `repos:` to expose via `claude --add-dir` (read/edit access)     |
| `model`        | yes      | Model identifier passed to Claude Code                                                 |
| `base_url`     | no       | OpenAI-compatible endpoint; if set, agent runs via proxy                               |
| `api_key_env`  | no       | Env var holding auth token for `base_url`                                              |

`repo` and every `extra_repos` entry must reference name declared in `repos:` — typos and duplicates of `repo` rejected at config load. Per-feature git worktrees apply only to primary repo; sibling checkouts via `extra_repos` accessed in place. Launcher and implementer both append one `--add-dir <abspath>` flag per extra repo to spawned `claude` invocation.

### How `cwd` and `--add-dir` are chosen

Both spawn paths (Stage 1 launcher, Stage 2 implementer) follow same rule: **`cwd` always = framework root** — directory containing `.ai/` and `.claude/`. Non-negotiable. Reason = discovery: Claude Code searches for `.claude/agents/` and `.claude/skills/` starting at cwd walking up. If we `cd`'d into sibling repo (`repo: backend` where `backend: ../backend`), walk-up would never pass through framework root — agent silently loses every project-scope subagent and skill.

To give agent read/edit access to actual code, framework computes `--add-dir` set per spawn via `ProjectConfig.add_dirs_for(agent, workspace=...)`:

| Path                                                | Goes into `--add-dir`?                                              |
|-----------------------------------------------------|---------------------------------------------------------------------|
| Agent's **workspace** — feature worktree if exists, else agent's primary `repo:` | Yes, unless already inside `cwd`        |
| Every entry in `extra_repos:`                       | Yes, unless already inside `cwd`                                    |
| Any path under `<framework-root>/...`               | No — Claude Code tools reach it walking down from cwd               |

Common single-repo case (`repos: app: .`): workspace IS framework root; `--add-dir` set empty; everything reachable from cwd; identical to before. New rule only matters for multi-repo setups — fixes silent skill-discovery break.

Agent told where code lives through `Workspace:` line injected into user prompt (Stage 1) or task prompt (Stage 2). Agent should treat Workspace path as mental working directory, use absolute paths (or `cd` into it) for shell commands, since actual shell cwd = framework root.

#### Per-feature repo sets

Many features span multiple repos — backend bug fix needing matching frontend tweak, shared-types update propagated to two clients, etc. Per-agent `repo:` and `extra_repos:` in `config.yaml` = wrong granularity: static binding, not feature-scoped.

Framework uses feature-scoped repo set, declared at feature creation, persisted to `.ai/state/features/<slug>/feature.yaml`:

```yaml
# .ai/state/features/fix-rendering-bug/feature.yaml
repos:
  - backend
  - shared
  - frontend
```

```bash
stepan feature start fix-rendering-bug \
    --repos backend,shared,frontend
```

Every subsequent `explore`, `propose`, and `implement` invocation against feature folds this list into launcher's `--add-dir` set (deduped against agent's primary repo and `extra_repos`, filtered for paths under framework root). Agent's user prompt also gains `Available repos:` block listing every checkout it can touch — CTO/CEO can reason about all in single session without editing `config.yaml`.

Validation runs at two points: at `feature start --repos a,b,c` time, and at every load via `FeatureStore.get()`. Unknown repo names raise `FeatureError` / `ConfigError` with list of declared repos. Sidecar file only written when list non-empty — simple single-repo features stay clutter-free.

### Knowledge vault lifecycle

Framework's `docs-librarian` agent maintains project-specific **Obsidian vault** as long-term memory. Vault lives outside `.ai/state/` (per-feature scratch) and outside source repos (code) — separate directory user owns, location set via `VAULT_PATH` in `.ai/.env`.

Vault has three lifecycle touchpoints, but only **one** = automatic write. Framework deliberately defers all vault-write moments to end of cycle, after user reviewed and approved every stage — mid-flow writes go stale moment review round changes anything.

1. **Bootstrap** — `stepan vault init` scaffolds canonical layout into fresh (or partially-populated) vault. Idempotent; never overwrites. Creates `_index/{MOC,tags,glossary}.md`, standard folder skeleton (`architecture/`, `domain/`, `guides/`, `runbooks/`, `references/`, `projects/`, `templates/`) with `_README.md` per folder, and 8 note-type templates copied from `template/.ai/vault-templates/` into `<vault>/templates/`. Templates ship with framework but user can edit in-place per project before bootstrapping. Init command lives in `orchestrator/vault.py`.

2. **Read during design loop (optional)** — when `--vault` passed to `design` / `explore` / `propose` / `document`, CEO and CTO authorised to dispatch `docs-librarian` for prior-art *search* (read-only). Librarian returns summary of relevant existing notes so agent can ground work in what project already knows. Default OFF — vault search costs real tokens, most sessions don't need it. **CEO and CTO explicitly forbidden from dispatching `docs-librarian` for *writes* during design.** Their job = produce `proposal.md`, `feature.md`, `design.md`, and task files on disk. Nothing else.

3. **Capture at `feature finish --document`** — **single auto-write** moment. After user reviewed proposal, design, *and* implementation and approved final result, they run `stepan feature finish <slug> --document`. Dispatches docs-librarian one time, *before* removing worktree, to write comprehensive capture: feature/bundle overview notes, any ADRs from design, per-Bundle CHANGELOG entries per `obsidian-vault` skill's section 6 format, and cross-links between them. If capture run fails (non-zero exit), worktree NOT removed — user told to retry. User can opt out by running `feature finish` without `--document`.

   `stepan document <code-path>` = parallel capture path for documenting *existing* code outside any feature pipeline. Separate trigger, also user-driven.

Why no auto-capture during design? User reviews proposal, design, and implementation between when artifacts written and when feature approved done. Any review round can change anything. Doc captured at "CTO finished design.md" reflects design as of that moment — not approved final state. Extra writes-then-rewrites burn tokens and produce vault history not matching what shipped. Deferred-capture model = framework's deliberate fix.

Librarian runs via dedicated launcher entry point `build_capture_plan(config, feature)` that spawns docs-librarian directly (bypassing CEO/CTO chain). Agent configured in `.ai/config.yaml` with `stage: design` so picks up design MCP profile (includes file tools librarian needs).

#### Verification: the readback contract

Docs-librarian returns structured **Vault report** to caller on every write invocation, listing absolute vault paths under `### Created` and `### Updated` sections. Caller (CEO, CTO, or `document-code-section` skill) required to `Read` every listed path and verify file exists with claimed content before treating dispatch as successful. If any path missing or mismatched, caller re-dispatches librarian with explicit "you previously claimed to write X but file doesn't exist" feedback.

Prompt-level discipline, not Python check — verification enforced by caller agent's reasoning, not framework code. Reason: framework can't reach into in-session Task dispatch to inspect what librarian did. Next-best mechanism = make caller distrust by default and re-verify, which agent prompts now require.

### Secrets via `.ai/.env`

API keys for MCP servers (GitHub, Sentry, Linear, …) and other sensitive values live in `.ai/.env`, gitignored by `.ai/.gitignore` shipped at install. Stepan loads this file into `os.environ` at config load time using `os.environ.setdefault`, so:

- Real environment variables (exported in shell, set by CI) **always win** over `.ai/.env`. File = fallback, not authority.
- `${VAR}` references inside `config.yaml` resolve against merged environment — per-agent fields like `base_url:` can pull from `.ai/.env` directly.
- `${VAR}` references inside `mcp.claude.json` expanded by Claude Code itself at MCP-server launch time using env it inherits from spawned `claude` subprocess (which inherits from launcher, which loaded `.ai/.env`). Canonical pattern from Claude Code MCP guide.
- Subprocess environment composition (`launcher.py:_compose_env`, `implementer.py:_compose_env`) does `os.environ.copy()` — loaded values flow into every spawned `claude` automatically, no per-agent plumbing.

Parser intentionally tiny — lives in `config.parse_dotenv`, handles `KEY=value`, `export KEY=value`, single/double quoting, and `#` comments. No escape sequences, no command substitution, no variable chaining: same shape as `docker --env-file` and un-fancy subset of `python-dotenv`. No new runtime dependency.

Committed `.ai/.env.example` documents expected variable names, all values commented out — fresh checkout knows exactly what secrets project needs without leaking any.

Each `agents:` key must match file at `.claude/agents/<name>.md`. Stepan's `config.read_agent_prompt(name)` strips YAML frontmatter, returns body = agent's system-prompt addendum.

## Stage 1 — Design

`stepan feature explore <slug> "feature description"` and `stepan feature propose <slug>` both launch one Claude session at project root with:

- Base system prompt from `.ai/shared/system-prompt.md` plus body of relevant subagent file (`.claude/agents/ceo.md` or `.claude/agents/cto.md`)
- `--mcp-config .ai/mcp.claude.json --strict-mcp-config`
- `cwd` set to **framework root** (directory containing `.ai/` and `.claude/`). Mandatory: Claude Code discovers project-scope agents and skills from cwd — multi-repo setup with `repo: ../sibling` would otherwise lose access to framework's `.claude/` entirely.
- One `--add-dir <abspath>` per entry in `add_dirs_for(agent)` — agent's primary repo (when outside framework root), every `extra_repos` entry, deduped, anything already inside `cwd` filtered out.
- `Workspace:` line in initial user message pointing at absolute path of agent's primary repo — design session knows where code lives even though shell cwd = framework root.
- Feature's slug, proposal path, tasks dir, and current task summary as first user message (or "features in flight" listing if no feature selected)

Inside that session, Claude = orchestrator. Reads feature's proposal and tasks dir, talks to user about feature, decomposes work into task files, dispatches research subagents via in-session `Task` tool when deeper analysis needed. Coordination happens in Claude's reasoning, not Python.


Output: filled-in `feature.md` plus one task file per implementation unit under `.ai/state/features/<slug>/tasks/`. Each task self-contained — context, acceptance criteria, file list, design notes — with `assignee:` set to right specialist subagent.

## Stage 1 (unified entry) — `stepan feature design`

Framework ships two Stage 1 entry models, both producing same outputs (`proposal.md`, `feature.md`, `design.md`, task files):

| Command | Processes spawned | When to use |
|---|---|---|
| `stepan feature design` | **1** (CEO entry, dispatches CTO via in-session Task tool) | Default. Iterate from idea → proposal → design in one session. CTO inherits CEO's full conversation context — including user clarifications — without re-explaining. |
| `stepan feature explore` then `stepan feature propose` | **2** (separate CEO process, then separate CTO process) | Legacy two-step flow. Use for hard handoff between exploration and decomposition (e.g. walking away after exploration, or different humans drive each stage). |

Unified `design` flow saves per-spawn cost of second process: `claude` startup, MCP server initialisation, framework system prompt, base context. For fast-iterating user = dominant token cost in Stage 1.

### How inline escalation works

`build_design_plan` in `orchestrator/launcher.py` constructs LaunchPlan with CEO as role. Initial user message contains `## Mode` section telling CEO it's running inside unified session, explicitly authorising CTO dispatch via in-session `Task` tool. CEO subagent prompt has corresponding "Inline design escalation" section defining:

- When to escalate (user agreed proposal + scenarios final)
- What to pass CTO (feature slug, summary of clarifications from conversation not in docs, repo set, explicit "write design.md and task files" instruction)
- How to handle CTO return (summarise for user, ask if want to iterate or proceed to Stage 2)
- How to handle CTO clarification requests (re-dispatch with answers)

CTO subagent prompt has "Invocation context" section distinguishing two cases — standalone via `propose` (user in chat) vs subagent dispatch from CEO session (user NOT in chat, CEO = proxy). In subagent mode CTO forbidden from asking clarifying questions in chat; instead returns structured "Needs clarification" response and CEO asks user.

### Stage 2 also uses single session (`stepan feature build`)

Both stages now use same single-session, Task-tool-dispatch model. Stage 2 = `stepan feature build <slug>`, spawns CTO walking every ready task by dispatching assigned specialist via in-session `Task` tool. User stays in loop after every task — no unsupervised execution, no `--permission-mode bypassPermissions`, no reviewing log file after fact.

## Stage 1 (alternate entry) — Document existing code section

Standard Stage 1 flow (`explore` → `propose`) = *forward* work: idea → feature → tasks → code. Framework also ships *reverse* flow for capturing existing code into project's Obsidian knowledge vault: `stepan document <code-path>`.

Flow = three-agent chain orchestrated inside one Claude session:

1. **CTO (entry point)** — analyses code section structurally. Builds inventory (public surface, domain model, key flows, dependencies, persistence, test coverage) without modifying code. Read-only.
2. **CEO** — dispatched by CTO via in-session `Task` tool. Receives CTO's technical brief, produces business-level description (purpose, audience, business model, business flows). "What does this mean for people who use product" layer.
3. **docs-librarian** — dispatched by CTO via `Task` tool with both technical brief and business description. Decides where in vault hierarchy new notes belong, searches for prior art to avoid duplication, writes notes per `obsidian-vault` skill conventions, updates index/MOC/glossary.

Playbook for CTO = `document-code-section` skill at `template/.claude/skills/document-code-section/SKILL.md`. Skill codifies seven-step flow (inventory → flows → vault search → technical brief → CEO synthesis → docs-librarian writeup → user report) — orchestration logic lives in markdown user can edit, not Python user must fork.

CLI command does almost nothing:

1. Resolves user-provided `code_path` against CTO's primary repo (or as absolute path).
2. Builds Stage-1 launch plan with `cto` as role, framework root as `cwd`, resolved code path's containing directory as workspace, custom initial user message pointing at path telling CTO to use `document-code-section` skill.
3. Runs plan via same `launcher.run()` used for `explore` and `propose`.

`--feature <slug>` optional — only matters if want documentation pass scoped to feature's per-feature `repos:` set (see "Per-feature repo sets"). Standard use case = documenting isolated piece of codebase unrelated to any in-flight feature.

Output = **vault notes**, not tasks. Nothing in `.ai/state/features/` touched. Use when goal = "capture what exists" not "ship what's new".

**Prerequisites:** `VAULT_PATH` must be set in `.ai/.env` so docs-librarian knows where to write. If unset, docs-librarian refuses to operate (no default guessed).

## Stage 2 — Build

`stepan feature build <slug>` launches single interactive Claude session with CTO as entry point. Framework selects every task with `status: ready` whose `assignee` = implementation-stage agent, lists in initial user message, instructs CTO to walk them in order dispatching assigned specialist via in-session `Task` tool.

User stays in loop for every task:

1. CTO announces which task about to dispatch and to which specialist, waits for user go-ahead.
2. Specialist subagent runs in own context window (reasoning stays out of parent's tokens; only return value comes back).
3. CTO summarises what specialist did: files changed, tests run, issues encountered.
4. User reviews and can: proceed to next task, retry, fix something specialist missed, redirect to different specialist, or skip.
5. Once task approved, CTO marks `status: done` in task file on disk, moves on.

Deliberately **not** unsupervised. Previous model spawned one `claude --print` per task with `--permission-mode bypassPermissions` — agent had full system access, user only saw log after fact. Build model keeps operator in loop — safer, more flexible, better results because user can course-correct between tasks instead of reviewing fait accompli.

### Parallel dispatch

When several ready tasks have disjoint `blocked_by` chains **and** disjoint
"Files of interest", the CTO dispatches them as parallel `Task` calls in one
message; the user checkpoint moves from per-task to per-wave. Git operations
are serialised (specialists in a wave don't commit; commits happen one at a
time after the wave returns) because parallel commits race on the git index.

### Stage 2 — Headless (`feature build --headless`)

The unattended counterpart, for CI and autopilot use. For each selected
ready task, `orchestrator/headless.py` runs the task's assigned specialist
directly as `claude -p --output-format stream-json --max-turns N`:

- The event stream is written verbatim to
  `.ai/state/sessions/<task_id>/<utc-stamp>.jsonl` — transcripts are
  machine-written, not a prompt convention.
- `cost_usd` and `session_id` from the final result event land in the task
  file's frontmatter (cost telemetry and resume both come free from this).
- Task status advances through the enforced state machine:
  `ready → in_progress → done` on success, `→ blocked` on failure/timeout.

The module stays a *launcher* — it schedules one process and records the
outcome; all reasoning happens inside the Claude session. The
`feature/autopilot` branch builds its loop on this primitive (see the ADR
in ROADMAP.md).

### Stage 2 — Agent Teams (`feature build --team`, experimental)

Opt-in: sets `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` and instructs the CTO
to act as team lead — seed the shared team task list from `tasks/`
(preserving `blocked_by`), let teammates self-assign, and mirror every
completion back to the task files, which remain the source of truth.

### Why no "subagent nesting depth"

Claude Code subagents cannot spawn subagents — there is no depth setting.
Stepan gets *effectively deeper* delegation three ways: parallel `Task`
dispatch inside one session, agent teams (lead + teammates), and headless
process-level chaining where each `claude -p` run is a fresh top-level
process and the task files are the handoff medium. The third is unbounded.

## Hooks (machine-enforced discipline)

`template/.claude/settings.json` wires two hooks (scripts in `.ai/hooks/`):

- **PreToolUse on Bash** (`guard-git-push.sh`) — blocks force pushes,
  `--no-verify`, and pushes to protected branches (main/master/develop/
  production/staging). The worst-case git rules are machinery, not prompt
  text; feature-branch pushes stay allowed for the documented
  implementation→review transition.
- **SubagentStop** (`journal.sh`) — appends one line per finished subagent
  to `.ai/state/journal.md`, a machine-written dispatch trail.

Per-agent frontmatter adds: `permission-mode: plan` on read-only reviewers
(security-expert, performance-expert — kernel-enforced read-only on top of
the tools allowlist; qa-expert keeps allowlist-only because it must execute
test suites), and `memory: true` on docs-librarian (persistent map of the
vault across dispatches).

## CLI surface

```
stepan install <path>                          # cp -r template/{.ai,.claude} → <path>/

stepan feature start <slug>                    # mkdir + git worktree add
stepan feature start <slug> --no-worktree
stepan feature finish <slug>                   # git worktree remove
stepan feature finish <slug> --document        # vault CHANGELOG, then remove worktree
stepan feature list
stepan feature show <slug>

stepan feature design <slug> "<idea>"          # Stage 1 (unified CEO+CTO, recommended)
stepan feature explore <slug> "<idea>"         # Stage 1 (CEO only, legacy)
stepan feature propose <slug>                  # Stage 1 (CTO only, legacy)
stepan document <code-path>                    # Stage 1, document existing code
stepan document <code-path> --feature <slug>

stepan feature build <slug>                    # Stage 2, interactive CTO+specialists
stepan feature build <slug> --headless         # Stage 2, unattended (stream-json, cost capture)
stepan feature build <slug> --headless --task <id>
stepan feature build <slug> --team             # Stage 2, experimental agent teams

stepan doctor                                  # preflight: binary, config, agents, skills, MCP
stepan status                                  # per-feature task counts
stepan tasks list                              # all features
stepan tasks list --feature <slug>             # one feature
stepan tasks show <id>                         # cat one task

stepan sessions list                           # transcripts (newest first)
stepan sessions search "<regex>"               # grep across transcripts
stepan sessions show <task_id>                 # print one transcript

stepan vault init                              # bootstrap the Obsidian vault layout
stepan vault init --path /path                 # explicit override; default is $VAULT_PATH
```

All commands operate on current working directory's `.ai/` unless `--project <path>` given.

## Token efficiency

Framework should cost **fewer total tokens** for any non-trivial feature than iterating with single Claude Code session. Mechanisms:

1. **Shared base prompt.** One ~500-token base, inherited by every subagent. Subagent bodies ~50–80 lines.
2. **Per-task context manifests.** Every task file has `Files of interest` section. Implementer reads only those files, not whole repo.
3. **Tier models.** Opus for design and security review, Sonnet for routine implementation, Haiku for triage and summarisation. Configured per-agent in `config.yaml`.
4. **Stage separation.** Implementation tasks don't carry design-stage reasoning history — get only task brief.
5. **Tight tools allowlists.** Read-only reviewers get `Read, Bash, Grep, Glob` only. Implementers get `Read, Edit, Write, Bash, Grep, Glob`. Smaller toolsets = smaller tool definitions in context window.
6. **Skills loaded lazily.** Skill only enters context when owning subagent spawned.
7. **Subagent context isolation.** Each specialist dispatched via `Task` tool runs in own context window. Reasoning never lands in parent CTO's tokens — only return value does.

## Constraints around feature parallelism

- Tasks within single feature share one worktree — per-feature parallelism bounded by Claude's ability to merge edits cleanly.
- Cross-feature parallelism bounded by shared side-effects (DB, Docker compose, dev server). Stepan does not solve this — user picks parallelism levels safe for their setup.
- Stepan never merges. `feature finish` removes worktree but leaves branch for user to review and merge.
- **Multi-repo via `extra_repos:` not worktree-aware.** Per-feature worktrees apply only to primary `repo:`. Sibling checkouts in `extra_repos:` accessed in place — cross-repo edits not branched per feature. If need atomic cross-repo branching, manage sibling checkouts yourself or split work into per-repo features linked by `blocked_by`.

## Roadmap

- `stepan feature review <slug>` command fanning out three review-only experts (`qa-expert`, `security-expert`, `performance-expert`) over every implementation task in feature.
- Optional `index.json` task cache for projects with thousands of tasks (only if scanning becomes slow).

## What's gone (and why)

| Removed                          | Reason                                                          |
|----------------------------------|-----------------------------------------------------------------|
| Beads + Dolt server              | SQL database for TODO list = wrong abstraction                  |
| `project_root.py` (998 lines)    | All defensive bookkeeping; now zero code needed                 |
| Redis pub/sub + `redis_bus.py`   | Sequential Python spawning doesn't need event bus               |
| `.ai-overrides/` overlay system  | Edit in place simpler than three-layer merge                    |
| `overlay.py`, `_collect_mcp_*`   | Made obsolete by no-overlay model                               |
| `isolation.py` + lock files      | One project per directory; isolation free                       |
| `monitor.py` dashboard           | `cat .ai/state/tasks/*.md` = better dashboard                   |
| `approval.py` gate machinery     | Approvals become natural prompts in launcher session            |
| `memory.py` self-learning push   | Replaced by pull-based skills                                   |
| `agent_runner.py` spawn machinery| Replaced by much simpler launcher + implementer modules         |
| `tools/redis_tool.py`, `bd_safe` | CLIs they wrapped gone                                          |
| `docker-compose.yml`             | Nothing left to run in Docker                                   |
| `projects/<name>/` per-project   | Each project owns own `.ai/` and `.claude/`                     |
| Generic `implementer` agent      | Replaced by 10 specialist subagents with tight tool allowlists  |
| `.ai/agents/<role>/CLAUDE.md`    | Replaced by Claude Code-native `.claude/agents/<name>.md`       |
| `agents/<role>/.claude/skills/`  | Replaced by flat `.claude/skills/<slug>/SKILL.md`               |
| Flat `.ai/state/tasks/` pile     | Replaced by per-feature folders + git worktrees                 |

Python launcher drops from ~7200 lines to ~1000–1200 lines.

## Intentional non-goals

- No multi-project registry. Each project owns own `.ai/` and `.claude/`.
- No upgrade-in-place mechanism. To update: `git pull` framework repo and re-run `install` (prompts before overwriting modified files).
- No web UI, no dashboard, no monitoring daemon.
- No cross-agent message bus.
- No automatic test running, deploy, or CI integration.
- No mixing LLM backends *within* single Stage 1 session. Backend separation per-stage (and per-agent in Stage 2), not per-task.
- No second source of truth for agents or skills. Stepan and Claude Code read same files.
