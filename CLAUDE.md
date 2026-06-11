# Stepan AI

Minimal multi-agent framework for shipping software with Claude Code. Thin Python launcher around Claude Code multi-agent capabilities. Holds project role prompts, MCP config, task store, config file — gets out of way.

## Read first

- `ARCHITECTURE.md` — design principles, repo layout, two-stage flow.
- `template/.ai/` — what `install` copies into project.
- `orchestrator/` — Python launcher (~4.9k LOC incl. doctor + headless; no daemons, no databases).

## Quickstart

```bash
# Install dev dependencies and the package itself
make install-dev

# Install the framework into a project
stepan install /path/to/myproject
cp /path/to/myproject/.ai/config.yaml.example /path/to/myproject/.ai/config.yaml
$EDITOR /path/to/myproject/.ai/config.yaml

# Preflight
cd /path/to/myproject
stepan doctor

# Stage 1 — interactive design session (unified CEO+CTO)
stepan feature design <slug> "Add document search"

# Stage 2 — build (interactive, CTO dispatches specialists)
stepan feature build <slug>
stepan feature build <slug> --headless   # unattended; cost + transcript recorded
stepan feature build <slug> --team       # experimental agent teams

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

- Tasks live in markdown files; no database. Status changes must follow the
  state machine in `orchestrator/tasks.py` (`ALLOWED_TRANSITIONS`).
- One config file per project (`.ai/config.yaml`); no overlays.
- Python launcher = *launcher*, not coordinator. Coordination happens inside Claude sessions via in-session `Task` tool. `headless.py` schedules processes; it never reasons.
- LOC budget: keep `orchestrator/` lean — prefer moving content (templates, prompts, seed files) into `template/` over Python code; new modules need a launcher-shaped justification. Module crosses 350 lines → split. (Historical 1500-LOC target retired 2026-06-10; current reality ~4.9k with doctor + headless.)
- No new runtime deps without strong reason (currently: PyYAML only).
- Discipline that must hold unattended belongs in hooks (`template/.ai/hooks/`), not prompt text.
