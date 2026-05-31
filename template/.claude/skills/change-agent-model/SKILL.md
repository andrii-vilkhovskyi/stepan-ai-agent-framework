---
name: change-agent-model
description: Change which LLM model or provider an agent uses. Use when the user asks to "switch <agent> to opus", "use Sonnet for backend-engineer", "make CTO use Gemini", "change the default model for <agent>", "route <agent> to LM Studio", or any request that changes the model/provider for one or more agents.
---

# Skill: Change an Agent's Model

## When to Use

User wants change model, provider, or base URL for agent(s). Could be framework-wide default flip ("every project use Sonnet for backend-engineer") or project-specific override ("on tidly, route CTO to Opus, keep others on Sonnet").

## Resolution Precedence — Know This First

For each agent at spawn, `orchestrator/llm_backend.py` resolves backend in this order (first non-None wins):

1. `project.yaml` → `llm_overrides[<role>]`
2. `project.yaml` → `llm_overrides[<resolved specialist>]`
3. `project.yaml` → `llm` (project-wide default)
4. `agents/<name>/agent.yaml` → `default_llm` (framework default)
5. Claude Code built-in defaults (user's `~/.claude`)

Pick layer matching user intent:

| User says…                                  | Edit this                                         |
|---------------------------------------------|---------------------------------------------------|
| "Change the default model for CTO"          | `agents/cto/agent.yaml`                           |
| "On tidly, CTO should use Sonnet"           | `projects/tidly/project.yaml` → `llm_overrides.cto` |
| "All agents on tidly should use Gemini"     | `projects/tidly/project.yaml` → `llm` block       |
| "backend-engineer should run on LM Studio"  | See `configure-llm-backends` — needs proxy        |

If unclear, **ask** before editing. Framework-level change affects every project; override only affects one.

## Mechanism 1: Framework-Level Default (agents/<name>/agent.yaml)

Edit `agents/<NAME>/agent.yaml`:

```yaml
default_llm:
  provider: anthropic
  model: claude-opus-4-7
```

Valid model strings:

- `claude-opus-4-7` — orchestration, design, high-stakes reasoning
- `claude-sonnet-4-6` — execution, most day-to-day work
- `claude-haiku-4-5-20251001` — cheap, fast, simple edits only

## Mechanism 2: Project Override (projects/<name>/project.yaml)

Add or edit `llm_overrides` block:

```yaml
# projects/<project>/project.yaml
llm_overrides:
  cto:
    provider: anthropic
    model: claude-opus-4-7
  backend-engineer:
    provider: anthropic
    model: claude-sonnet-4-6
```

Keys can be generic role name (`backend-engineer`) or resolved specialist name (`php-symfony-engineer`). Resolver checks both.

## Mechanism 3: Project-Wide Default

Set one model for every agent on project:

```yaml
# projects/<project>/project.yaml
llm:
  provider: anthropic
  model: claude-sonnet-4-6
```

Use sparingly — per-agent overrides usually better. Different agents benefit from different models.

## Non-Anthropic Providers

If user wants LM Studio, Gemini, OpenAI, or any OpenAI-compatible backend, **stop and switch to `configure-llm-backends` skill** — has full recipe including proxy setup. Non-Anthropic providers need translator proxy (e.g. `claude-code-router`) plus config change.

## Preconditions

1. Confirm **agent name** (or "all agents").
2. Confirm **target model** and **provider**.
3. Confirm **scope**: framework-wide or project-specific.
4. If non-Anthropic: redirect to `configure-llm-backends`.

## Verification Steps

```bash
# 1. YAML still parses
python3 -c "import yaml; yaml.safe_load(open('<edited file>'))"

# 2. Resolver returns the expected backend
python3 -c "
from orchestrator.config import load_project_config, load_agent_config
p = load_project_config('<project>')
a = load_agent_config('<agent>', p)
b = p.resolve_llm(a.name, a.name, agent_default=a.default_llm)
print('provider =', b.provider if b else None)
print('model    =', b.model if b else None)
"
```

Printed provider/model must match what user asked for.

## Report Format

Tell user:

- Which file(s) edited
- Which precedence layer that touches (framework default vs project override)
- Resolver output confirming change
- Whether other agents affected (for project-wide `llm` changes)
- How to test: spawn agent on trivial task, confirm `AGENT_LLM_BACKEND` in logs shows new backend
