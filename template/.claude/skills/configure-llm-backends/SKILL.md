---
name: configure-llm-backends
description: Set up or reconfigure LLM backend routing for non-Anthropic providers (LM Studio, Google Gemini, OpenAI, vLLM, Ollama, any OpenAI-compatible endpoint). Use when the user asks to "route <agent> to LM Studio", "use Gemini for docs-librarian", "run this locally with a free model", "set up a local model backend", or any request that involves a non-Anthropic provider.
---

# Skill: Configure Non-Anthropic LLM Backends

## When to Use

User wants agents on a non-Anthropic model: LM Studio (local), Google
Gemini, OpenAI, vLLM, Ollama, llama.cpp, or any OpenAI-compatible endpoint.

Pure Anthropic model swaps (opus ↔ sonnet ↔ haiku) → use
`change-agent-model` skill instead.

## Architecture — Must Understand Before Editing

Stepan spawns the `claude` CLI. Claude Code talks the Anthropic Messages
API, so non-Anthropic backends need a **translator proxy** running locally —
it exposes an Anthropic-compatible endpoint and forwards requests to the
real backend. Stepan only sets env vars at spawn time:

- `agent.base_url` → `ANTHROPIC_BASE_URL`
- `agent.api_key_env` → resolved from environment → `ANTHROPIC_AUTH_TOKEN`
  (the launcher **errors** if the variable is declared but unset)

Popular proxies (pick one — config identical from Stepan's side):

- **claude-code-router** (recommended) — routes by model name, supports
  OpenAI / Gemini / DeepSeek / Ollama / LM Studio out of the box.
- **claude-code-proxy** — minimal Anthropic→OpenAI translator.
- **LiteLLM Proxy** — with the Anthropic adapter enabled.

## Preconditions

1. User has (or will install) a translator proxy. Confirm which one and
   which port.
2. Paid providers (Gemini, OpenAI) — API key available as an env var.
   Never hardcoded in YAML.
3. Local providers (LM Studio, Ollama) — model already loaded and serving.

If the proxy is not set up yet, tell the user exactly what to install and
configure — do NOT leave a broken config.yaml.

## Config Shape

All backend config lives in `.ai/config.yaml` under the agent:

```yaml
agents:
  python-backend:
    stage: implementation
    repo: app
    model: qwen/qwen2.5-coder-32b-instruct   # name the proxy expects
    base_url: ${LM_STUDIO_URL}                # proxy endpoint, via .ai/.env
    api_key_env: LM_STUDIO_KEY                # optional for local

  docs-librarian:
    stage: design
    repo: app
    model: gemini-2.5-pro
    base_url: http://localhost:3456           # claude-code-router
    api_key_env: GEMINI_API_KEY
```

| Field         | Required   | Notes                                                |
|---------------|------------|------------------------------------------------------|
| `model`       | yes        | Model name the proxy expects (passed to `--model`)   |
| `base_url`    | yes        | HTTP URL of the proxy or local server                 |
| `api_key_env` | for paid   | Env var *name* holding the key — never the key itself |

Agents with `base_url:` automatically get the slim MCP profile
(`.ai/mcp.lmstudio.json`) — local models choke on large tool sets.

### Secrets Policy

**Never** put API keys in committed files. Always:

1. Add the key to `.ai/.env` (gitignored): `GEMINI_API_KEY=AIza...`
2. Reference by name: `api_key_env: GEMINI_API_KEY`

`${VAR}` interpolation in config.yaml resolves against the environment
(including `.ai/.env`) at config load time.

## Recipe: LM Studio (local, offline)

1. User starts LM Studio on `http://localhost:1234` with a coding model
   loaded (Qwen2.5-Coder 32B or better — the floor for real work).
2. User runs `claude-code-router` pointing at the LM Studio OpenAI
   endpoint. Config in `~/.claude-code-router/config.json`.
3. Add `LM_STUDIO_URL=http://localhost:3456` to `.ai/.env`
   (the router, NOT LM Studio directly).
4. Set the agent's `model:` + `base_url: ${LM_STUDIO_URL}` as above.

## Caveats to Mention

- **Tool use fidelity varies by model.** Claude Code relies on structured
  tool calls. Frontier models (Gemini 2.5 Pro+, Qwen2.5-Coder 32B+) work.
  Smaller local models hallucinate tool calls and break skills.
- **Context window** matters for CTO / planning roles. Don't route
  a 100-task decomposition to a 32k-context model. Keep design-stage
  agents (CEO/CTO) on Anthropic models.
- **Prompt caching and extended thinking** — Anthropic-specific. Degrade
  or disappear on non-Anthropic backends.

## Verification Steps

```bash
# 1. Config parses and agents validate
python3 -c "import yaml; yaml.safe_load(open('.ai/config.yaml'))"
stepan doctor

# 2. Proxy is reachable (sanity check)
curl -sS -o /dev/null -w '%{http_code}\n' <base_url>/v1/models || \
  echo 'proxy not reachable — tell the user to start it'
```

## Report Format

Tell user:

- Exact config.yaml block added/edited
- Proxy they need running (name + port)
- Env vars needed in `.ai/.env`
- `stepan doctor` output
