# Stepan AI

Minimal multi-agent framework for shipping software with Claude Code. Thin Python launcher around Claude Code multi-agent capabilities. Holds project role prompts, MCP config, task store, config file — gets out of way.

## Read first

- `ARCHITECTURE.md` — design principles, repo layout, two-stage flow.
- `template/.ai/` — what `install` copies into project.
- `orchestrator/` — Python launcher (~1k LOC, no daemons, no databases).

## Quickstart

```bash
# Install dev dependencies and the package itself
make install-dev

# Install the framework into a project
stepan install /path/to/myproject
cp /path/to/myproject/.ai/config.yaml.example /path/to/myproject/.ai/config.yaml
$EDITOR /path/to/myproject/.ai/config.yaml

# Stage 1 — interactive design session
cd /path/to/myproject
stepan feature explore <slug> "Add document search"
stepan feature propose <slug>

# Stage 2 — build (interactive, CTO dispatches specialists)
stepan feature build <slug>

# Inspect
stepan status
stepan tasks list
stepan tasks show <id>
```

## Daily commands

```bash
make lint         # ruff
make typecheck    # mypy --strict
make test         # pytest
make check        # all of the above
```

## Conventions for agents working on this repo

- Tasks live in markdown files; no database.
- One config file per project (`.ai/config.yaml`); no overlays.
- Python launcher = *launcher*, not coordinator. Coordination happens inside Claude sessions via in-session `Task` tool.
- Keep `orchestrator/` under 1500 LOC. Module crosses 250 lines → split.
- No new runtime deps without strong reason.
