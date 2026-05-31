# MCP defaults

Documents project-agnostic MCP servers in `mcp.claude.json` (Stage 1 + Claude-backed Stage 2) and `mcp.lmstudio.json` (local-model Stage 2). All widely-used, well-maintained, need no project-specific config.

Edit JSON files in installed project to add/remove servers — framework hands them to `claude --print` via `--mcp-config`. Add project-specific servers (Sentry, GitHub, Postgres, Slack, internal tooling) same way.

## What ships, and why

| Server                | Where               | Purpose |
|-----------------------|---------------------|---------|
| `context7`            | claude + lmstudio   | Up-to-date library doc lookup. Highest-value MCP for code-touching agents — pulls current API refs instead of stale training data. |
| `sequential-thinking` | claude only         | Anthropic structured-reasoning MCP. Scratchpad for multi-step deliberation without polluting main conversation. Used by design agents (CEO/CTO). |
| `playwright`          | claude only         | Browser automation for e2e tests and visual verification. Used by `e2e-test-expert`, `qa-expert`, `frontend`. |
| `fetch`               | claude + lmstudio   | Fetch/convert web pages to markdown. Lets `security-expert` chase CVEs, `devops` read vendor docs, CTO pull RFCs without leaving session. |
| `memory`              | claude only         | Knowledge-graph memory shared across sessions. CEO/CTO use it to remember decisions, vocabulary, constraints between feature proposals. |

## Why two files

Stage 2 implementers can run on Claude or local OpenAI-compatible backend (LM Studio, Ollama, vLLM, …) via [claude-code-router](https://github.com/musistudio/claude-code-router). Local models often choke on too many tools, so `mcp.lmstudio.json` = strict subset of `mcp.claude.json`: two MCPs that pay for themselves at every step (`context7`, `fetch`), nothing more. Code-aware symbol navigation comes from the built-in `LSP` tool — no MCP needed.

Stepan picks which file per agent based on whether agent has `base_url:` in `.ai/config.yaml`. See `config.mcp_for(agent)`.

## Per-subagent allowlists

Each subagent in `.claude/agents/` declares MCP servers it can use in `tools:` frontmatter (using `mcp__<server>` form). Adding server to `mcp.claude.json` does NOT auto-expose to every agent — must widen relevant agent's allowlist. Intentional: keeps security/QA reviewers locked down, keeps each implementer's tool surface small.

Defaults:

- `ceo` — `context7`, `sequential-thinking`, `fetch`, `memory`
- `cto` — `context7`, `sequential-thinking`, `fetch`, `memory`
- `docs-librarian` — `context7`, `fetch`
- `php-laravel-backend` — `context7`
- `python-backend` — `context7`
- `frontend` — `context7`, `playwright`
- `devops` — `context7`, `fetch`
- `php-test-expert` — `context7`
- `python-test-expert` — `context7`
- `e2e-test-expert` — `playwright`, `context7`
- `qa-expert` — `playwright`, `context7`, `fetch`
- `security-expert` — `context7`, `fetch`
- `performance-expert` — `context7`

All agents have access to the built-in `LSP` tool for code navigation (no MCP wiring needed).

## Prerequisites

- `npx` (ships with Node.js ≥ 18) — needed for `context7`, `sequential-thinking`, `playwright`, `memory`.
- `uvx` (ships with [`uv`](https://github.com/astral-sh/uv)) — needed for `fetch`.
- For `playwright`: `npx playwright install` once to download browser binaries.

## Removing what you don't need

Backend-only repo? Drop `playwright` and `frontend` from allowlists. No knowledge-graph memory wanted? Drop `memory`. Each removal = one line in JSON plus matching trims in relevant subagent files. Framework enforces no particular shape — defaults, not requirements.

## Cross-session memory: grep first, mempalace if you outgrow it

Every Stage 2 task spawn writes verbatim transcript to `.ai/state/sessions/<task_id>/<UTC-stamp>.log`. Piles up forever, forms complete record of what each agent did, decided, tried.

Framework ships built-in grep over that pile. No database, no index, no daemon — for 10–500 features and few thousand transcripts, plain regex over file contents = milliseconds:

```bash
# List recent transcripts (newest first), with optional filters.
stepan sessions list
stepan sessions list --feature add-search --since 7d
stepan sessions list --task add-search-001

# Grep across transcripts. The pattern is a Python regex.
stepan sessions search "graphql|grpc" --feature add-search
stepan sessions search "TypeError" --since 24h -C 5
stepan sessions search "WHY" --case-sensitive

# Print one transcript end-to-end (the most recent for that task).
stepan sessions show add-search-001
```

`--feature` resolves to "every transcript whose task lives in this feature". `--task` = exact-match. `--since` accepts `30s`, `15m`, `2h`, `7d`, `3w`. Default match case-insensitive; pass `--case-sensitive` to flip. `-C N` = same context flag as `grep`. Hits printed grouped by file with two lines context above/below.

If you outgrow plain grep — typically hundreds of features, thousands of sessions, "conversation where we decided X" no longer findable by keyword — next step up = vector-based memory MCP. Framework does **not** ship one by default (it's a database, architecture says no databases) but [mempalace](https://github.com/milla-jovovich/mempalace) is one reasonable option. Wire as opt-in MCP without modifying framework — add to project's `mcp.claude.json`:

```bash
pip install mempalace
mempalace init ~/.mempalace/<your-project>
mempalace mine .ai/state/sessions/ --mode convos
```

```json
"mempalace": {
  "command": "python",
  "args": ["-m", "mempalace.mcp_server"],
  "env": { "MEMPALACE_PALACE": "${HOME}/.mempalace/your-project" }
}
```

Then widen relevant subagent's `tools:` allowlist to include `mcp__mempalace__*` for specific tools you want exposed. Framework neither blesses nor maintains this integration — you own install, indexing schedule, upgrade path.

## Adding a server that needs credentials

Most non-trivial MCP servers need API token. Framework loads `.ai/.env` (gitignored) into process environment at config load time, Claude Code expands `${VAR}` refs inside `env:` block of each MCP server entry. Secret in `.ai/.env` = visible end-to-end without touching git.

1. Add secret to `.ai/.env` (copy `.ai/.env.example` if haven't yet — file gitignored by `.ai/.gitignore`):

   ```
   GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   SENTRY_AUTH_TOKEN=sntrys_xxxxxxxxxxxxxxxxxxxxxxxx
   ```

2. Reference from `.ai/mcp.claude.json` via `${VAR}`:

   ```json
   "github": {
     "command": "npx",
     "args": ["-y", "@modelcontextprotocol/server-github"],
     "env": { "GITHUB_TOKEN": "${GITHUB_TOKEN}" }
   },
   "sentry": {
     "command": "npx",
     "args": ["-y", "@sentry/mcp"],
     "env": { "SENTRY_AUTH_TOKEN": "${SENTRY_AUTH_TOKEN}" }
   }
   ```

3. Widen relevant subagent's `tools:` allowlist in `.claude/agents/<agent>.md` to include `mcp__github__*` (or whichever tools you want exposed).

Real env vars (exported in shell, set by CI) always override `.ai/.env` — loader uses `os.environ.setdefault`, so file = fallback, not authority. CI/CD pipelines can inject same secrets via `env:` blocks in workflow YAML, framework picks them up without code change.
