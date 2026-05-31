---
name: wire-mcp-server
description: Add, edit, or remove an MCP (Model Context Protocol) server on an existing agent. Use when the user asks to "give <agent> access to <tool>", "connect <agent> to <service>", "add MCP for <X> to <agent>", "wire up GitHub/Postgres/Slack/Figma for <agent>", "remove MCP <name> from <agent>", or any request that touches an agent's tool surface via MCP. Picks the right placement (framework-wide vs project override), updates the JSON safely, and verifies it parses.
---

# Skill: Wire an MCP Server to an Agent

## When to Use

User wants give agent new tool — or remove one — exposed via Model Context Protocol. Examples:

- "Give backend-engineer access to our staging Postgres"
- "Connect docs-librarian to GitHub so it can read PRs"
- "Add the Figma MCP to the designer agent, but only on this project"
- "Drop the Slack MCP from the CTO — it's noisy"
- "Wire up Context7 for php-symfony-engineer"

User wants brand-new agent (not extending existing one) → use `create-agent` instead — scaffolds `.mcp.json` as part of agent directory.

User wants CLI-based tool (`bd`-style command, not long-running MCP server) → does **not** belong in `.mcp.json`. Add skill instead via `author-agent-skill`.

## Preconditions

Confirm before writing anything:

1. **Which agent?** Must exist under `agents/<name>/`. List candidates if unclear.
2. **Which MCP server?** Pick from catalog below or get from user:
   - npm package or binary path
   - Required env vars (treated as secrets — see below)
   - Whether stdio (`command` + `args`) or SSE (`url`) transport
3. **Scope — framework-wide or project-only?** Decision tree:

   | Change applies to…                              | Edit this file                                              |
   |----------------------------------------------------------|-------------------------------------------------------------|
   | Every project using this agent                       | `agents/<NAME>/.claude/.mcp.json`                           |
   | Only one project (framework installed in product repo)   | `<PRODUCT_REPO>/.ai-overrides/agents/<NAME>/.claude/.mcp.json` |
   | Only one project, framework NOT installed in product repo | `projects/<PROJECT>/overrides/agents/<NAME>/.claude/.mcp.json` |

   **Default to project-override** when MCP exposes project-specific secrets (e.g. one project's `DATABASE_URL`). Default to **framework-wide** for tools agent role universally needs (e.g. Context7 for any backend engineer).

   **CRITICAL — locating `<PRODUCT_REPO>` for project overrides.** Canonical home for project-scoped overrides = `.ai-overrides/` **inside product repo**, NOT `projects/<name>/overrides/` in framework repo. Framework-repo path = last-resort staging slot for projects not installed yet. Before falling back to staging, MUST do ALL:

   1. Read `projects/<PROJECT>/project.yaml`, resolve `repos.*.path` value (may be `${VAR}` — expand via env). That's authoritative product repo path.
   2. If path still template placeholder (e.g. `${MAIN_REPO_PATH}`, `git@github.com:org/repo.git`, or `name: my-project`), check sibling directories: `ls ..` — directory matching `<PROJECT>` or containing `.ai-framework/` + `.ai-overrides/` almost certainly it.
   3. If candidate found, confirm by checking for `.ai-framework/` and/or `.ai-overrides/` at root — presence means framework installed and `.ai-overrides/` is canonical target.
   4. Only if steps 1–3 all fail → write to `projects/<PROJECT>/overrides/` in framework repo. MUST tell user it's staging placement and ask whether to promote it.

   Do NOT silently default to framework-repo staging path just because running from inside framework repo. That's mistake this note exists to prevent.

4. **Secret handling.** Every credential MUST use env-var placeholder, never inlined:

   ```jsonc
   "env": { "DATABASE_URL": "${DATABASE_URL}" }   // ✅ correct
   "env": { "DATABASE_URL": "postgres://..." }    // ❌ never
   ```

   User puts actual value in `.env` (framework root) or project's `.env`. If none yet, tell them which env vars to add.

If any unclear, use `AskUserQuestion` (if available) before touching files.

## Files to Touch

### Adding to existing `.mcp.json`

`Read` file first, parse JSON, add new key under `mcpServers`, write back. **Never** use `Edit` for surgical JSON edits — always read-parse-write so can't produce invalid JSON.

```python
# Mental model — actually use the Read + Write tools
import json
data = json.loads(read("agents/<NAME>/.claude/.mcp.json"))
data.setdefault("mcpServers", {})["<server-name>"] = { ... }
write("agents/<NAME>/.claude/.mcp.json", json.dumps(data, indent=2) + "\n")
```

If file not exist (project override scope, first MCP added), create with full skeleton:

```json
{
  "mcpServers": {
    "<server-name>": { ... }
  }
}
```

### Removing a server

Read, parse, `del data["mcpServers"]["<server-name>"]`, write back. If result leaves `mcpServers` empty, **keep empty object** — do not delete key. Other tooling expects it to exist.

### Project-override placement

Canonical location **always** inside product repo:

```
<product-repo>/.ai-overrides/agents/<NAME>/.claude/.mcp.json
```

May be running from inside framework repo, but that does NOT change where file should land — product repo still target. Resolve `<product-repo>` using procedure in Preconditions step 3 (read `project.yaml`, expand env vars, fall back to scanning sibling directories for `.ai-framework/` + `.ai-overrides/`).

**Only** if product repo genuinely cannot be located (project is stub template, framework never installed) → fall back to:

```
projects/<PROJECT>/overrides/agents/<NAME>/.claude/.mcp.json
```

Treat this fallback as staging — flag explicitly in summary, ask user whether to promote once product repo known.

Stepan merges these on top of framework-level file at spawn time. **Project-level entries override framework-level entries with same key**, so naming matters: use same `<server-name>` only if actually want to replace framework-wide one.

## MCP Server Catalog

Ready-to-paste blocks. Drop any into `mcpServers` object. Update env vars as noted.

### `github` — GitHub repos, issues, PRs

```json
"github": {
  "command": "npx",
  "args": ["-y", "@anthropic-ai/github-mcp"],
  "env": {
    "GITHUB_TOKEN": "${GITHUB_TOKEN}"
  }
}
```

Required env: `GITHUB_TOKEN` (PAT with `repo` scope; `read:org` if need org listings).

### `postgres` — Read/write SQL

```json
"postgres": {
  "command": "npx",
  "args": ["-y", "@anthropic-ai/postgres-mcp"],
  "env": {
    "DATABASE_URL": "${DATABASE_URL}"
  }
}
```

Required env: `DATABASE_URL`. **Use read-only role for production databases.** If project has multiple environments, scope override per-project so each gets own URL.

### `context7` — Library/framework documentation

```json
"context7": {
  "command": "npx",
  "args": ["-y", "@upstash/context7-mcp@latest"],
  "env": {}
}
```

No secrets. Safe default for any execution agent writing code against third-party libraries.

### `filesystem` — Scoped local filesystem access

```json
"filesystem": {
  "command": "npx",
  "args": [
    "-y",
    "@modelcontextprotocol/server-filesystem",
    "${ALLOWED_PATH}"
  ],
  "env": {}
}
```

Required env: `ALLOWED_PATH` — absolute path agent allowed to read/write. **Always scope tightly.** Never set to `$HOME`.

### `slack` — Read/post messages

```json
"slack": {
  "command": "npx",
  "args": ["-y", "@modelcontextprotocol/server-slack"],
  "env": {
    "SLACK_BOT_TOKEN": "${SLACK_BOT_TOKEN}",
    "SLACK_TEAM_ID": "${SLACK_TEAM_ID}"
  }
}
```

Required env: `SLACK_BOT_TOKEN`, `SLACK_TEAM_ID`. Bot user must be invited to any channel you want it to read.

### `figma` — Read Figma files and frames

```json
"figma": {
  "command": "npx",
  "args": ["-y", "figma-developer-mcp"],
  "env": {
    "FIGMA_API_KEY": "${FIGMA_API_KEY}"
  }
}
```

Required env: `FIGMA_API_KEY` (personal access token). Read-only — Figma API doesn't allow writes.

> Code-aware symbol navigation is provided by the built-in LSP tool (no MCP wiring needed). Use it for `workspaceSymbol`, `documentSymbol`, `goToDefinition`, `findReferences`, etc.

> User asks for MCP server not in catalog → ask for package name + transport + required env vars. **Never invent package name** — will hallucinate non-existent server and agent fail at spawn time.

## Updating Agent's Prompt

Adding new MCP usually means agent doesn't know it exists. Update `agents/<NAME>/CLAUDE.md` (or project override `CLAUDE.md`) with one-paragraph entry under "Tools" or "MCP Access":

```markdown
## MCP Access

- **github** — Use to read PRs, file issues, browse repos. Auth via `GITHUB_TOKEN`.
- **postgres** — Read-only against `${DATABASE_URL}`. Use for schema lookups, never for migrations.
```

Without this note, agent often forgets tool exists. MCP being wired = necessary but not sufficient.

## Verification

Run these, report results in summary. If any fail, fix before declaring success.

1. **JSON parses:**
   ```bash
   python3 -c "import json; json.load(open('agents/<NAME>/.claude/.mcp.json'))" \
       && echo "JSON_OK"
   ```

2. **Required env vars documented.** Check `.env.example` mentions every `${VAR}` added. If not, add with placeholder value and comment explaining purpose.

3. **Project loader still works** (only if touched project override):
   ```bash
   python3 -c "from orchestrator.config import load_project_config; \
       load_project_config('<project>')"
   ```

4. **Agent spawn dry-run** (when feasible):
   ```bash
   stepan status --project <project>
   ```
   Confirms project + agent config still resolve cleanly.

## Output Style

When done, report:

- File(s) edited (with full path)
- Server added/removed/changed (one line)
- Scope (framework-wide / project override) and **why**
- Env vars user must add to `.env` if new
- Verification commands ran and result

Example summary:

```
Edited: agents/backend-engineer/.claude/.mcp.json
Added:  postgres → @anthropic-ai/postgres-mcp (stdio)
Scope:  framework-wide (every project's backend-engineer needs schema lookups)
Env:    DATABASE_URL — add to .env (already in .env.example)
Verify: JSON_OK ✓ ; stepan status loads ✓
Note:   Updated agents/backend-engineer/CLAUDE.md with MCP usage paragraph.
```

## Boundaries

- **Never** inline secrets. Always env-var placeholders.
- **Never** invent npm package names. If don't know real package, ask.
- **Never** add MCP servers to agents without documented use — bloated tool surfaces hurt model performance and burn tokens at spawn time.
- **Never** remove MCP server without confirming no skill or prompt references it. Grep agent's `CLAUDE.md` and `.claude/skills/` first.
- **Never** edit `orchestrator/` Python to "support" new MCP. MCP wiring = config-only.
