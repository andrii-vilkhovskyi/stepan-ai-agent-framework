---
name: change-agent-model
description: Change which LLM model or provider an agent uses. Use when the user asks to "switch <agent> to opus", "use Sonnet for backend-engineer", "make CTO use a local model", "change the default model for <agent>", "route <agent> to LM Studio", or any request that changes the model/provider for one or more agents.
---

# Skill: Change an Agent's Model

## Where models are configured

Two places, with different effects:

1. **`.ai/config.yaml` → `agents.<name>.model`** — the model Stepan passes
   via `claude --model` when it launches a top-level session for that agent
   (`stepan feature design/build`, `stepan minor-change`). This is the one
   that matters for launcher-spawned sessions.
2. **`.claude/agents/<name>.md` frontmatter → `model:`** — the model used
   when the agent is dispatched *in-session* as a subagent via the `Task`
   tool. Keep the two consistent unless the user explicitly wants them to
   differ (e.g. cheaper model for subagent dispatches).

## Valid model strings

Prefer **aliases** — Claude Code resolves them to the current best model of
each tier, so config never goes stale:

- `opus` — orchestration, design, high-stakes reasoning (CEO, CTO, security-expert)
- `sonnet` — execution, most day-to-day specialist work
- `haiku` — cheap, fast: triage, docs-librarian lookups

Pin an exact id (`claude-fable-5`, `claude-opus-4-8`, `claude-haiku-4-5-20251001`)
only when the user needs reproducibility. For non-Anthropic backends the id is
whatever the provider serves (see `configure-llm-backends`).

## Procedure

1. Read `.ai/config.yaml`, find the agent under `agents:`.
2. Edit `model:` in place. For a local/OpenAI-compatible provider also set
   `base_url:` (and `api_key_env:` if the endpoint needs auth) — see
   `configure-llm-backends` for the full setup.
3. Mirror the change in `.claude/agents/<name>.md` frontmatter `model:`
   (alias form: `opus` / `sonnet` / `haiku`) unless told otherwise.
4. Verify: `stepan doctor` — it warns on model ids that are neither a
   Claude alias nor a `claude-*` id when no `base_url` is set.

## Example

User: "run python-backend on LM Studio, keep tests on sonnet"

```yaml
# .ai/config.yaml
agents:
  python-backend:
    stage: implementation
    repo: app
    model: qwen2.5-coder-32b          # whatever LM Studio serves
    base_url: ${LM_STUDIO_URL}
    api_key_env: LM_STUDIO_KEY        # optional
  python-test-expert:
    stage: implementation
    repo: app
    model: sonnet
```

## Report back

- File(s) edited and the exact `model:` values now in effect.
- Whether `.claude/agents/<name>.md` was kept in sync.
- Output of `stepan doctor` model checks.
