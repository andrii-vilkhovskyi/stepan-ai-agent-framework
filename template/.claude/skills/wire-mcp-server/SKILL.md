---
name: wire-mcp-server
description: Add, edit, or remove an MCP (Model Context Protocol) server on an existing agent. Use when the user asks to "give <agent> access to <tool>", "connect <agent> to <service>", "add MCP for <X> to <agent>", "wire up GitHub/Postgres/Slack/Figma for <agent>", "remove MCP <name> from <agent>", or any request that touches an agent's tool surface via MCP. Updates the JSON safely and verifies it parses.
---

# Skill: Wire an MCP Server

## When to Use

User wants an agent to gain (or lose) an MCP tool surface: database access,
GitHub, Slack, Figma, a custom internal server. Examples:

- "Give the CTO read access to our Postgres"
- "Wire up the GitHub MCP for php-laravel-backend"
- "Remove the playwright MCP from qa-expert"

Procedural knowledge (how to do something) → use `author-agent-skill`
instead. MCP servers = tool surfaces; skills = procedures.

## Where MCP config lives in Stepan

Two layers, both in this project (no overlays):

1. **Server definitions** — `.ai/mcp.claude.json` (full set, design stage
   and Claude-backed Stage 2) and `.ai/mcp.lmstudio.json` (minimal subset
   for local-model agents — small models choke on large tool sets; only
   add a server there if the local agent truly needs it).
2. **Per-agent allowlist** — the agent's `tools:` and `mcpServers:` fields
   in `.claude/agents/<name>.md` frontmatter. A server defined in the JSON
   but absent from the agent's allowlist is invisible to that agent.

`stepan install` also generates a root `.mcp.json` (from `mcp.claude.json`)
so manually opened `claude` sessions get the same servers — keep it in sync
when you edit `mcp.claude.json` (regenerate by copying the file).

See `.ai/MCP-DEFAULTS.md` for the rationale behind the shipped defaults.

## Preconditions

1. **Which agent?** Must exist at `.claude/agents/<name>.md`.
2. **Which server?** Real package only — **never invent npm package
   names**; a hallucinated server fails at spawn time. Not in the catalog
   below → ask for package name + transport + required env vars.
3. **Secret handling.** Every credential MUST use an env-var placeholder,
   never inlined:

   ```jsonc
   "env": { "DATABASE_URL": "${DATABASE_URL}" }   // ✅ correct
   "env": { "DATABASE_URL": "postgres://..." }    // ❌ never
   ```

   The actual value goes in `.ai/.env` (gitignored).

## Editing the JSON

`Read` the file, parse, modify, `Write` back whole — **never** surgical
`Edit` on JSON, so you can't produce an invalid file.

- **Add:** new key under `mcpServers`.
- **Remove:** delete the key; if `mcpServers` ends up empty, keep the empty
  object — don't delete the key.
- Then update the agent's frontmatter: add/remove the server name in
  `mcpServers:` and the matching `mcp__<server>__*` pattern in `tools:`.

## MCP Server Catalog

Ready-to-paste blocks for `mcpServers`:

```jsonc
"github":     { "command": "npx", "args": ["-y", "@anthropic-ai/github-mcp"],
                "env": { "GITHUB_TOKEN": "${GITHUB_TOKEN}" } },          // PAT, repo scope
"postgres":   { "command": "npx", "args": ["-y", "@anthropic-ai/postgres-mcp"],
                "env": { "DATABASE_URL": "${DATABASE_URL}" } },          // read-only role for prod!
"context7":   { "command": "npx", "args": ["-y", "@upstash/context7-mcp@latest"] },  // no secrets
"playwright": { "command": "npx", "args": ["-y", "@playwright/mcp@latest"] },
"fetch":      { "command": "uvx", "args": ["mcp-server-fetch"] },
"slack":      { "command": "npx", "args": ["-y", "@modelcontextprotocol/server-slack"],
                "env": { "SLACK_BOT_TOKEN": "${SLACK_BOT_TOKEN}",
                         "SLACK_TEAM_ID": "${SLACK_TEAM_ID}" } },
"figma":      { "command": "npx", "args": ["-y", "figma-developer-mcp"],
                "env": { "FIGMA_API_KEY": "${FIGMA_API_KEY}" } }         // read-only
```

> Code-aware symbol navigation is the built-in LSP tool — no MCP wiring
> needed (`workspaceSymbol`, `goToDefinition`, `findReferences`, …).

## Updating the Agent's Prompt

A newly wired MCP usually means the agent doesn't know it exists. Add a
one-paragraph entry to the body of `.claude/agents/<name>.md`:

```markdown
## MCP Access

- **postgres** — Read-only against `${DATABASE_URL}`. Use for schema
  lookups and verifying data; never for migrations.
```

Without this note the agent often forgets the tool exists. Wired =
necessary, not sufficient.

## Verification

```bash
python3 -c "import json; json.load(open('.ai/mcp.claude.json'))" && echo JSON_OK
stepan doctor          # validates all MCP JSON files parse
grep -n "<server-name>" .ai/.env.example || echo "document new env vars in .env.example"
```

## Output Style

Report:

- File(s) edited (full paths)
- Server added/removed/changed (one line)
- Agent frontmatter changes (tools / mcpServers)
- Env vars the user must add to `.ai/.env`
- Verification results

## Boundaries

- **Never** inline secrets. Always env-var placeholders.
- **Never** invent npm package names. Don't know the real package → ask.
- **Never** add MCP servers to agents without a documented use — bloated
  tool surfaces hurt model performance and burn tokens at spawn time.
- **Never** remove a server without confirming no skill or prompt
  references it. Grep `.claude/agents/` and `.claude/skills/` first.
- **Never** edit `orchestrator/` Python to "support" a new MCP. MCP wiring
  is config-only.
