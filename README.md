# Stepan AI

A minimal multi-agent framework for shipping software with Claude Code.

The framework is a thin Python launcher around Claude Code's own multi-agent
capabilities. It does not run a database, a daemon, or a message bus. It
holds your project's subagent definitions, skills, MCP configuration, task
store, and one config file — and gets out of the way.

## Why

Most "agent frameworks" build elaborate orchestration layers in Python and
end up fighting their own infrastructure. This one takes the opposite bet:
**Claude Code already has subagents, skills, and an in-session `Task` tool
that dispatches work in parallel.** All we need on top is:

1. A place for tasks to live (markdown files on disk).
2. A way to launch a Claude session with the right subagent prompt and MCP
   config (Stage 1: design).
3. A way to fan out per-task `claude --print` invocations (Stage 2:
   implementation), each in the right repo with the right model backend.

That's it. The Python launcher is ~1k lines. There is no Redis, no SQL,
no Beads, no overlays.

## How it works

- **Features are folders.** Each user-visible change lives at
  `.ai/state/features/<slug>/` with a `feature.md` proposal, a `tasks/`
  folder for implementation tasks, and a `notes/` scratchpad. Each feature
  optionally gets its own git worktree at `.ai/worktrees/<slug>` so two
  features can be implemented in parallel without their files colliding.
- **Stage 1 — Design.** `stepan feature start <slug>` creates the
  feature folder. `stepan feature design <slug> "<idea>"` then launches
  a single Claude session that loads the CEO as the entry point and
  dispatches the CTO via the in-session `Task` tool — one process, one
  set of context, no re-explaining. The session writes `proposal.md`,
  `feature.md`, `design.md`, and the task files. (Two-step legacy flow
  `feature explore` → `feature propose` is still supported for hard
  handoffs.) Per-repo git worktrees and branches are created later by
  the project's `git-workflow` skill once design is signed off.
- **Stage 2 — Build.** `stepan feature build <slug>` launches
  a single interactive session with the CTO as the entry point. The CTO
  walks the ready tasks in order and dispatches each one's assigned
  specialist subagent via the in-session `Task` tool. You stay in the
  loop: after every task the CTO summarises what the specialist did, you
  review, and you tell the CTO to proceed, retry, or redirect. No
  unsupervised execution, no permission walls.
- **Subagents are Claude Code-native.** Every agent is a single file at
  `.claude/agents/<name>.md` with YAML frontmatter (`name`, `description`,
  `tools`, `model`, `skills`). The launcher reads exactly what Claude
  Code reads — there is no second source of truth.
- **Skills come along for the ride.** Reusable how-to docs live at
  `.claude/skills/<name>/SKILL.md` and are referenced from a subagent's
  `skills:` frontmatter field. Claude Code auto-discovers them; subagents
  share skills (e.g. `api-builder` is used by both backends).
- **Sane MCP defaults.** Every install ships with a project-agnostic
  baseline of MCP servers — `context7` (live library docs),
  `sequential-thinking`, `playwright`, `fetch`, and `memory` — wired into
  the right subagents. Code-aware symbol navigation is provided by the
  built-in `LSP` tool, so no symbol-navigation MCP is bundled. See
  `.ai/MCP-DEFAULTS.md` for the full table and remove what you don't
  need. Add project-specific servers (Sentry, GitHub, Postgres, Slack, …)
  by editing `.ai/mcp.claude.json` directly.
- **Backends.** Stage 1 always runs on Claude (Opus by default). Stage 2 can
  run on Claude (Sonnet) or on any OpenAI-compatible local model via a
  proxy like [claude-code-router](https://github.com/musistudio/claude-code-router)
  pointed at LM Studio. The handoff between stages is markdown task files,
  so the stages are fully decoupled.

See `ARCHITECTURE.md` for the longer treatment.

## The agent roster

The framework ships a focused set of specialist subagents instead of one
generic "implementer". Pick the ones your stack needs and delete the rest.

**Design (Stage 1, interactive):**

- `ceo` — turns a fuzzy idea into 2–6 epics. Skills: `feature-explorer`,
  `epic-writer`.
- `cto` — decomposes one epic into ready-to-implement tasks. Skills:
  `arch-decision`, `task-decomposer`, `design-writer`, `pr-reviewer`.
- `docs-librarian` — cheap (Haiku) helper for documentation hygiene and task
  triage. Skills: `obsidian-vault`, `vault-search`, `vault-writer`.
- `framework-engineer` — Opus helper that maintains the framework itself
  inside an installed project: authors new project-scope subagents, writes
  new skills, wires MCP servers, switches agents between LLM backends.
  Touches `.claude/` and `.ai/` only, never application code. Skills:
  `create-agent`, `author-agent-skill`, `add-project-skill`,
  `change-agent-model`, `configure-llm-backends`, `override-agent`,
  `wire-mcp-server`.

**Implementation specialists (Stage 2, parallel-friendly):**

- `php-laravel-backend` — Laravel 10/11/12, Eloquent ORM, PSR. Skills:
  `laravel-builder`, `eloquent-builder`.
- `python-backend` — FastAPI / Flask / Django, SQLAlchemy, Celery. Skills:
  `api-builder`, `service-builder`, `model-builder`, `migration-runner`.
- `frontend` — Twig, Stimulus, vanilla JS/TS, React, Tailwind, Encore/Vite.
- `devops` — Docker, k8s, Terraform, GitHub Actions, nginx, systemd.
- `php-test-expert` — PHPUnit, Laravel Feature/HTTP tests, RefreshDatabase,
  Eloquent factories, Bus/Queue/Event/Mail fakes. Skills: `phpunit-runner`.
- `python-test-expert` — pytest, fixtures, parametrize, factories.
- `e2e-test-expert` — Playwright (preferred), Cypress, Laravel Dusk.

**Read-only reviewers (Stage 2, no Edit/Write tools):**

- `qa-expert` — walks acceptance criteria, hunts edge cases, produces a
  pass/fail QA report.
- `security-expert` — runs on **Opus**; audits for injection, authn/authz,
  crypto, supply chain, and CWE-tagged findings.
- `performance-expert` — N+1 queries, hot loops, bundle bloat, cache misses,
  with quantitative findings.

Each specialist has a tight `tools:` allowlist in its frontmatter. The
review-only experts are restricted to `Read, Bash, Grep, Glob` so they
physically cannot edit code.

## Install

```bash
git clone git@github.com:andrii-vilkhovskyi/stepan-ai-agent-framework.git
cd stepan-ai-agent-framework
make install-dev
```

## Command structure

The CLI is `stepan`. Commands follow one rule:

| Pattern | Example | Meaning |
|---|---|---|
| `stepan feature <verb> <slug> [opts]` | `stepan feature design add-search "..."` | Verb acts on **one specific feature**. Slug is positional, always. |
| `stepan <noun> <verb> [--feature <slug>] [opts]` | `stepan tasks list --feature add-search` | Verb queries / inspects across features. Slug is an optional flag. |
| `stepan <verb> [args]` | `stepan install /path`, `stepan status` | Top-level verbs that don't target a feature. |

Feature lifecycle (every verb takes the slug positionally):

```bash
stepan feature start    <slug> [--title ...] [--repos a,b,c]
stepan feature design   <slug> "<idea>" [--vault]      # Stage 1, recommended
stepan feature explore  <slug> "<idea>" [--vault]      # Stage 1, legacy two-step
stepan feature propose  <slug>          [--vault]      # Stage 1, legacy two-step
stepan feature build    <slug>          [--vault]      # Stage 2 (interactive CTO)
stepan feature finish   <slug> [--document]
stepan feature list
stepan feature show     <slug>
```

Cross-feature inspection (`--feature` filters, doesn't target):

```bash
stepan tasks    list  [--feature <slug>]
stepan tasks    show  <id>
stepan sessions list  [--feature <slug>] [--task <id>] [--since 7d]
stepan sessions show  <task_id>
stepan sessions search "<regex>" [--feature <slug>] [-C N]
stepan status
```

Other:

```bash
stepan install      /path/to/project
stepan document     <code-path> [--feature <slug>] [--vault]
stepan vault   init [--path /path]
stepan concept start|finish|list|show <slug>
stepan minor-change [--repos a,b] [--vault] "<request>"
```

## Use

### 1. Install the framework into your project

```bash
stepan install /path/to/myproject
```

This copies `template/.ai/` and `template/.claude/` into `myproject/`. After
install you own those files and edit them in place. The two trees split
along Claude Code's own conventions:

- `.ai/` — framework state (config, task store, session logs, MCP profiles).
- `.claude/` — Claude Code-native files (subagent definitions, skills).

### 2. Configure

```bash
cd /path/to/myproject
cp .ai/config.yaml.example .ai/config.yaml
$EDITOR .ai/config.yaml
```

A minimal `.ai/config.yaml`:

```yaml
project: myproject
repos:
  app: .

agents:
  ceo:
    stage: design
    model: claude-opus-4-7
  cto:
    stage: design
    model: claude-opus-4-7

  php-laravel-backend:
    stage: implementation
    repo: app
    model: claude-sonnet-4-6
  php-test-expert:
    stage: implementation
    repo: app
    model: claude-sonnet-4-6
  qa-expert:
    stage: implementation
    repo: app
    model: claude-sonnet-4-6
  security-expert:
    stage: implementation
    repo: app
    model: claude-opus-4-7
```

Each `agents:` key must match a file in `.claude/agents/<name>.md`. The
launcher reads its system prompt from the body of that file.

To point a specialist at a local model:

```yaml
  python-backend:
    stage: implementation
    repo: app
    model: claude-sonnet-4-6
    base_url: ${LM_STUDIO_URL}    # claude-code-router endpoint
    api_key_env: LM_STUDIO_KEY    # env var name for the auth token
```

#### Secrets via `.ai/.env`

MCP servers like GitHub, Sentry, or Linear need API keys. The framework
loads `.ai/.env` (gitignored) into its process environment at config load
time, so any secret you put there is visible to:

- `${VAR}` interpolation inside `.ai/config.yaml`
- `${VAR}` interpolation inside `.ai/mcp.claude.json` (Claude Code expands
  `${VAR}` references in the `env:` block of each MCP server entry)
- every `claude` subprocess the launcher spawns

```bash
# Copy the stub and fill in your secrets.
cp .ai/.env.example .ai/.env
$EDITOR .ai/.env
```

```ini
# .ai/.env
GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
SENTRY_AUTH_TOKEN=sntrys_xxxxxxxxxxxxxxxxxxxxxxxx
```

Then reference the variables from `.ai/mcp.claude.json`:

```json
{
  "mcpServers": {
    "github": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-github"],
      "env": { "GITHUB_TOKEN": "${GITHUB_TOKEN}" }
    }
  }
}
```

`.ai/.env` is gitignored by the `.ai/.gitignore` shipped with `install`.
Real environment variables (exported in your shell, set by CI) **always
override** `.ai/.env` — the loader uses `os.environ.setdefault`, so the
file is a fallback. This means CI/CD pipelines can inject the same
secrets via their own `env:` blocks and the framework picks them up
without any code change. See `.ai/MCP-DEFAULTS.md` for the full
walk-through.

#### Multi-repo: one agent, several checkouts

Declare every checkout under `repos:` and grant a single agent access to
more than one via `extra_repos:`. The primary `repo:` becomes the agent's
working directory; each entry in `extra_repos:` is passed to Claude Code
as `--add-dir`, so the agent's `Read`/`Edit`/`Bash`/`Grep`/`Glob` tools
can reach across all of them.

```yaml
project: my-project
repos:
  backend: .
  frontend: ../my-project-frontend  # sibling checkout
  shared:   ../my-project-shared    # shared types/specs

agents:
  fullstack:
    stage: implementation
    repo: backend                   # cwd for the spawned `claude` process
    extra_repos:                    # also reachable via --add-dir
      - frontend
      - shared
    model: claude-sonnet-4-6
```

The names in `extra_repos:` are validated at config load time — typos
and duplicates of the primary `repo:` are rejected with a clear error.
Per-feature git worktrees still apply only to the primary repo; if you
need atomic cross-repo branching, manage the sibling checkouts yourself.

**Launch model.** Every spawned `claude` process runs with `cwd` set to
the **framework root** (the directory containing `.ai/` and `.claude/`),
not the agent's `repo:`. This is what makes `.claude/agents/` and
`.claude/skills/` discoverable in multi-repo setups — Claude Code walks
*up* from cwd to find them, so cd'ing into a sibling repo would silently
lose them. The agent's actual workspace (the worktree if a feature has
one, otherwise the primary repo) and every `extra_repo` are exposed via
`claude --add-dir`, and the agent is told the absolute workspace path
through a `Workspace:` line in its prompt. For single-repo projects
(`repos: app: .`) the workspace IS the framework root, so this is a
no-op — same behavior as before.

**Per-feature repo scope.** A *single* feature often spans multiple
repos: a backend bug fix might also need a frontend tweak and a
shared-types update. Declare the working set when you start the
feature:

```bash
stepan feature start fix-rendering-bug \
    --repos backend,shared,frontend \
    --title "Fix the rendering pipeline glitch"
```

This persists to `.ai/state/features/fix-rendering-bug/feature.yaml`
and is honored by every subsequent `explore`, `propose`, and
`implement` invocation against that feature: every named repo is
exposed via `claude --add-dir`, and the agent's user prompt gains an
"Available repos:" listing showing every checkout it can read and
edit. The CTO session can now reason about all configured codebases
at once instead of being scoped to a single `repo:` from
`config.yaml`.

`feature show <slug>` displays the configured repos. To change them
later, edit `.ai/state/features/<slug>/feature.yaml` directly:

```yaml
repos:
  - backend
  - shared
  - frontend
```

Names must reference declared `repos:` in `.ai/config.yaml`; typos are
rejected at `feature start` time and at every subsequent load.

### 3. Drive the pipeline

```bash
# Create a feature folder (worktrees come later, via the git-workflow skill)
stepan feature start add-search --title "Add document search"

# Stage 1 — single-session CEO + CTO (recommended)
# The CEO is the entry; when you're happy with the proposal/scenarios it
# dispatches the CTO via the in-session Task tool to write design.md and
# task files. One process, one set of context, no re-explaining.
stepan feature design add-search "Add full-text search to documents"

# ...or the legacy two-step flow if you prefer to break the work into
# explicit handoffs:
stepan feature explore add-search "Add full-text search to documents"
stepan feature propose add-search

# ...add --vault to any of the above when you want the agent to first
# search the Obsidian vault for prior art (default OFF — the search costs
# real tokens and most sessions don't need it):
stepan feature design add-search --vault "..."

# Stage 2 — build (interactive, CTO dispatches specialists)
stepan feature build add-search

# Inspect
stepan status
stepan feature list
stepan feature show add-search
stepan tasks list --feature add-search
stepan tasks show add-search-001

# Search past Stage 2 transcripts (grep over .ai/state/sessions/)
stepan sessions list --feature add-search --since 7d
stepan sessions search "graphql|grpc" --feature add-search
stepan sessions show add-search-001

# Document an existing code section into the Obsidian vault
stepan document src/Bundles/AccountingBundle
stepan document /abs/path/to/auth-service --feature audit-logs

# Bootstrap the Obsidian vault layout (run once per project)
stepan vault init

# When the feature is merged, finish it. (Worktree removal is owned by the
# project's git-workflow skill — `feature finish` does not touch worktrees.)
stepan feature finish add-search

# ...or, capture the feature into the vault first (CHANGELOG entries):
stepan feature finish add-search --document
```

> **Knowledge vault setup.** Both the documentation flow and the
> automatic CHANGELOG entries on `feature finish --document` need an
> Obsidian vault to write into. Set `VAULT_PATH` in `.ai/.env` to
> point at your vault directory, then run `stepan vault init` once.
> The init command is idempotent and creates the
> canonical layout: `_index/{MOC,tags,glossary}.md`, the standard
> folder skeleton (`architecture/`, `domain/`, `guides/`, `runbooks/`,
> `references/`, `projects/`, `templates/`) with a `_README.md` per
> folder, and 8 note-type templates (service / concept / ADR / guide
> / runbook / reference / bundle-overview / changelog-entry) in
> `templates/`. It never overwrites existing files, so you can edit
> any of the seeded content and re-run init safely.

> **Documenting existing code.** `stepan document <code-path>`
> spawns the CTO with the `document-code-section` skill. The CTO
> analyses the code structurally, dispatches the CEO via the in-session
> `Task` tool to synthesise a business-level description, and then
> dispatches the docs-librarian to write both into the Obsidian vault.
> The code is read-only — nothing in the documented section is
> modified. Use this when you want to capture an existing bundle /
> module / service in the knowledge base, separately from any feature
> you're shipping. Requires `VAULT_PATH` set in `.ai/.env` so the
> docs-librarian knows where the vault lives.

> **Capturing finished features.** Vault writes happen at one
> moment only: `feature finish --document <slug>`, **after you have
> reviewed proposal, design, and implementation and approved the
> final result**. The framework deliberately does NOT capture during
> Stage 1 (CEO/CTO design) or mid-implementation, because notes
> written then go stale the moment any review round changes
> something. The CEO and CTO are explicitly forbidden from
> auto-dispatching docs-librarian for vault writes — they only
> produce `proposal.md`, `feature.md`, `design.md`, and the task
> files on disk.
>
> When you're ready, `feature finish --document <slug>` dispatches
> the docs-librarian to capture a comprehensive snapshot of the
> approved feature: feature/bundle overview notes, any ADRs that
> surfaced during design, per-Bundle CHANGELOG entries, and the
> cross-links between them. If the capture run fails, the worktree
> is NOT removed — re-run after fixing the issue, or drop the flag
> to skip vault capture entirely.

> **Cross-session memory.** Stage 2 writes verbatim transcripts to
> `.ai/state/sessions/<task_id>/`. Use `sessions search` to grep across
> them. If you ever outgrow plain regex, see `.ai/MCP-DEFAULTS.md` for an
> opt-in [mempalace](https://github.com/milla-jovovich/mempalace) recipe
> (vector-based MCP, not shipped by the framework).

## Features and tasks

A *feature* is a folder bundling everything for one user-visible change:

```
.ai/state/features/add-search/
    proposal.md      # CEO: case for change (current state, gap, goal, direction)
    feature.md       # CEO: behavioral scenarios (audience, success, scenarios)
    design.md        # CTO: technical approach (components, data, API, ADRs)
    feature.yaml     # optional: per-feature repo set
    tasks/           # one markdown task file per implementation unit
    notes/           # scratch notes from CEO / CTO research dispatches
```

Sibling folders hold features in non-active states:

- `.ai/state/archive/YYYY-MM-DD--<slug>/` — shipped features, kept for the record. Move via `/archive-feature <slug>`.
- `.ai/state/backlog/<slug>/` — designed/explored features whose implementation is deferred (priority drop, blocker, vendor wait). Move via `/backlog-feature <slug> --reason "..."`. Restore via `/backlog-feature <slug> --restore`. Slug-only path so the feature reappears under `features/<slug>/` cleanly. Use this when you've done discovery on an idea and want to preserve the artifact without committing to ship.

The three docs split by **author** and **purpose**:

- `proposal.md` — **CEO**, the *why*. Current state of the relevant
  code, the gap, the goal of the feature, the proposed direction at a
  10,000-ft level. Read this first to understand "should we do this at
  all".
- `feature.md` — **CEO**, the *what*. Behavioral scenarios, audience,
  success metric, out-of-scope. The contract for what behavior the
  feature commits to. Each scenario should be testable from the user's
  perspective.
- `design.md` — **CTO**, the *how*. Technical approach, components,
  data model, API surface, trade-offs, constraints, architecture
  decisions, risks. Stage 2 implementer tasks read this as their
  primary spec.

Why three files instead of one big one: token efficiency at the
implementer (Stage 2 spawns load `design.md`, not the business
framing), distinct lifecycles (proposal stabilises early, scenarios
grow as edge cases appear, design iterates as constraints emerge),
and cleaner diffs (each file moves on its own clock). The launcher runs Stage 2 with `cwd` set
to `.ai/worktrees/<slug>` so two features can be implemented in parallel
without filesystem collisions. `.ai/state/` itself always lives in the
main checkout — only source files go into worktrees.

Tasks are markdown files in `.ai/state/features/<slug>/tasks/`. Each file
is YAML frontmatter plus a markdown body, Obsidian-compatible:

```markdown
---
id: myproject-001
title: Add Postgres tsvector index for documents
assignee: php-laravel-backend
status: ready
priority: high
stage: implementation
blocked_by: []
parent: myproject-epic-search
---

## Context
We currently scan documents linearly for search queries...

## Acceptance criteria
- [ ] Migration adds GIN index on `documents.search_vector`
- [ ] Backfill script populates existing rows
- [ ] Repository test for the new query path

## Files of interest
- src/Document/DocumentRepository.php
- migrations/*.php
```

The `assignee:` field must name an agent declared in `.ai/config.yaml`. The
framework only enforces the state machine `ready → in_progress → done`.
Anything else is freely editable.

## Customising agents and skills

Subagents and skills are plain markdown files. To tweak one:

- Edit `.claude/agents/<name>.md` to change the system prompt, tools
  allowlist, model, or skill list.
- Add a new skill at `.claude/skills/<slug>/SKILL.md` (with YAML
  frontmatter) and reference it from a subagent's `skills:` frontmatter
  field.
- Add a brand-new specialist by creating `.claude/agents/<new-name>.md` and
  declaring it in `.ai/config.yaml`. The launcher picks it up
  automatically.

…or just ask the `framework-engineer` agent to do any of the above for
you. It ships with seven skills covering exactly these workflows
(`create-agent`, `author-agent-skill`, `add-project-skill`,
`wire-mcp-server`, `change-agent-model`, `configure-llm-backends`,
`override-agent`) and is restricted to editing files under `.claude/` and
`.ai/`, so it cannot accidentally touch application code.

Because the files are Claude Code-native, anything you customise also works
when you open the project directly in Claude Code (no launcher
required).

## Layout

```
.
├── orchestrator/             # The Python launcher (~1k LOC)
├── template/                 # What `install` copies into a project
│   ├── .ai/                  #   framework state + MCP profiles
│   └── .claude/              #   Claude Code subagents + skills
├── .claude/skills/           # Framework-engineer skills (used when
│                             #   working ON this repo, not shipped)
├── tests/                    # Pytest suite
├── ARCHITECTURE.md           # Design principles + the long version
├── README.md                 # You are here
├── CLAUDE.md                 # Project guide for agents working on the framework
├── pyproject.toml
└── Makefile
```

## What's intentionally missing

- No database. Tasks are markdown files; if a project needs an index,
  Obsidian gives you one for free.
- No event bus. The launcher launches processes; there is nothing for
  them to gossip about.
- No overlays. After install, you own `.ai/` and `.claude/` and edit them
  in place.
- No web UI. `cat .ai/state/features/*/tasks/*.md` is the dashboard.
- No CI/deploy hooks. The framework doesn't push code; you do.
- No second source of truth for agents. The launcher reads exactly what
  Claude Code reads.

## License

MIT. See `LICENSE`.
