---
name: configure-llm-backends
description: Set up or reconfigure LLM backend routing for non-Anthropic providers (LM Studio, Google Gemini, OpenAI, vLLM, Ollama, any OpenAI-compatible endpoint). Use when the user asks to "route <agent> to LM Studio", "use Gemini for docs-librarian", "run this locally with a free model", "set up a local model backend", or any request that involves a non-Anthropic provider.
---

# Skill: Configure Non-Anthropic LLM Backends

## When to Use

User want agents on non-Anthropic model:
LM Studio (local), Google Gemini, OpenAI, vLLM, Ollama, llama.cpp, or
any OpenAI-compatible endpoint.

For pure Anthropic model swaps (opus ↔ sonnet ↔ haiku), use
`change-agent-model` skill instead.

## Architecture — Must Understand Before Editing

Framework always spawn `claude` CLI. Claude Code talk Anthropic
Messages API, so non-Anthropic backends need **translator proxy**
running locally — expose Anthropic-compatible endpoint, forward
requests to real backend. Framework not embed proxy — only set env vars at spawn time.

Popular proxies (pick one — config identical from framework side):

- **claude-code-router** (recommended) — route by model name, support
  OpenAI / Gemini / DeepSeek / Ollama / LM Studio out of box.
- **claude-code-proxy** — minimal Anthropic→OpenAI translator.
- **LiteLLM Proxy** — with Anthropic adapter enabled.

Full recipes in `docs/LLM_BACKENDS.md`. **Read that file before
editing anything.**

## Preconditions

1. User has (or will install) translator proxy. Confirm which one
   and which port.
2. For paid providers (Gemini, OpenAI), API key available as env var — never hardcoded in YAML.
3. For local providers (LM Studio, Ollama), model already loaded and serving.

If user not set up proxy yet, tell them exactly what to install and configure — do NOT leave broken `project.yaml`. Link to `docs/LLM_BACKENDS.md`.

## Config Shape

All LLM backend config live in `projects/<name>/project.yaml`:

```yaml
# Project-wide default backend (optional)
llm:
  provider: anthropic
  model: claude-sonnet-4-6

# Per-agent overrides
llm_overrides:
  backend-engineer:
    provider: lm-studio
    model: qwen/qwen2.5-coder-32b-instruct
    base_url: http://localhost:3456         # claude-code-router

  docs-librarian:
    provider: gemini
    model: gemini-2.5-pro
    base_url: http://localhost:3456
    api_key_env: GEMINI_API_KEY             # read from shell / .env
```

### Valid provider values

- `anthropic` — direct to Anthropic (no proxy needed)
- `lm-studio` — local LM Studio server (OpenAI-compatible)
- `gemini` — Google Gemini via proxy
- `openai` — OpenAI GPT-4o / GPT-5 via proxy
- `openai-compatible` — any OpenAI-compatible endpoint via proxy

### Fields

| Field         | Required  | Notes                                                       |
|---------------|-----------|-------------------------------------------------------------|
| `provider`    | yes       | One of the values above                                     |
| `model`       | yes       | Model name the proxy expects                                |
| `base_url`    | local/proxy | HTTP URL of the proxy or local server                     |
| `api_key_env` | for paid  | Env var name holding the key — never the key itself        |
| `extra_env`   | optional  | Additional env vars to forward (proxy-specific config)     |

### Secrets Policy

**Never** put API keys in `project.yaml`, `agent.yaml`, or any committed file. Always:

1. Add key to `.env` (gitignored): `GEMINI_API_KEY=AIza...`
2. Reference by name: `api_key_env: GEMINI_API_KEY`

Framework read `os.environ[api_key_env]` at spawn time, forward to Claude Code as `ANTHROPIC_AUTH_TOKEN`.

## Recipe: LM Studio (local, offline)

1. User start LM Studio on `http://localhost:1234` with coding model loaded (Qwen2.5-Coder 32B or better — floor for real work).
2. User run `claude-code-router` pointing at LM Studio OpenAI endpoint. Config in `~/.claude-code-router/config.json`.
3. In `projects/<project>/project.yaml`:

   ```yaml
   llm_overrides:
     backend-engineer:
       provider: lm-studio
       model: qwen/qwen2.5-coder-32b-instruct
       base_url: http://localhost:3456    # router, NOT LM Studio directly
   ```

4. No API key needed — `llm_backend.py` set dummy `local-no-auth` token automatically.

## Recipe: Google Gemini

1. User get API key from Google AI Studio.
2. User set `GEMINI_API_KEY` in `.env`.
3. User run `claude-code-router` with Gemini provider block.
4. In `projects/<project>/project.yaml`:

   ```yaml
   llm_overrides:
     docs-librarian:
       provider: gemini
       model: gemini-2.5-pro
       base_url: http://localhost:3456
       api_key_env: GEMINI_API_KEY
   ```

## Caveats to Mention to User

- **Tool use fidelity vary by model.** Claude Code rely on structured
  tool calls. Frontier models (Gemini 2.5 Pro, GPT-4o, Qwen2.5-Coder 32B+)
  work. Smaller local models hallucinate tool calls, break skills.
- **Context window** matter for CTO / planning roles. Don't route
  100-task decomposition to 32k-context model.
- **Prompt caching and extended thinking** Anthropic-specific — degrade or disappear on non-Anthropic backends.
- **Cost and latency** user's problem; framework not track spend per backend.

## Verification Steps

```bash
# 1. YAML parses
python3 -c "import yaml; yaml.safe_load(open('projects/<project>/project.yaml'))"

# 2. Full project load succeeds
python3 -c "from orchestrator.config import load_project_config; \
p=load_project_config('<project>'); \
print('llm_default:', p.llm_default); \
print('overrides:', list(p.llm_overrides.keys()))"

# 3. Resolver returns the expected backend for the target agent
python3 -c "
from orchestrator.config import load_project_config, load_agent_config
from orchestrator.llm_backend import build_backend_env, describe_backend
p = load_project_config('<project>')
a = load_agent_config('<agent>', p)
b = p.resolve_llm(a.name, a.name, agent_default=a.default_llm)
print(describe_backend(b))
print(build_backend_env(b))
"

# 4. Proxy is reachable (sanity check)
curl -sS -o /dev/null -w '%{http_code}\n' <base_url>/v1/models || \
  echo 'proxy not reachable — tell the user to start it'
```

## Report Format

Tell user:

- Exact `project.yaml` block added/edited
- Proxy they need running (name + port)
- Env vars to set in `.env`
- Verification output (`describe_backend` + `build_backend_env`)
- Pointer to `docs/LLM_BACKENDS.md` for proxy setup if not configured yet
