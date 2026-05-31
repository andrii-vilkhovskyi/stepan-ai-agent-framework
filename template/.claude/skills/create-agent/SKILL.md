---
name: create-agent
description: Scaffold a new agent role in the framework. Use when the user asks to "create a new agent", "add an agent for <X>", "we need a <role> agent", or "make an agent that handles <Y>". Produces a complete agents/<name>/ directory and wires it into the relevant project's repo-map.yaml.
---

# Skill: Create a New Agent

## When to Use

User wants new agent role. Examples:

- "Create a DevOps engineer agent that handles Terraform and ArgoCD"
- "We need a mobile-engineer agent for Swift + Kotlin"
- "Add a security-reviewer agent"

## Preconditions

1. Confirm **agent name** (kebab-case, e.g. `devops-engineer`,
   `security-reviewer`, `mobile-engineer`). Ask if unclear.
2. Confirm **default model**. Rule: orchestration/design
   → `claude-opus-4-7`; execution → `claude-sonnet-4-6`.
3. Confirm **which project(s)** use it, what **repos** it
   reads/writes per project.
4. Confirm whether it needs **MCP servers** (database, GitHub, Figma,
   Slack, …). Most execution agents don't; specialists may.

If user didn't specify, use `AskUserQuestion` (if
available) or ask inline before creating.

## Files to Create

New agent `<NAME>`:

```
agents/<NAME>/
├── CLAUDE.md                   # role prompt (required)
├── agent.yaml                  # metadata, default_llm (required)
└── .claude/
    ├── .mcp.json               # MCP servers (required — can be empty)
    └── skills/                 # agent-specific skills (optional, create dir if skills are added)
```

### `agents/<NAME>/CLAUDE.md`

Use this template. Replace `<NAME>`, `<ROLE DESCRIPTION>`,
`<RESPONSIBILITIES>`, `<BOUNDARIES>`, `<TECH STACK>`:

```markdown
# <Role Title>

You are the <Role Title> for this project. <1-2 sentences describing the
role and why it exists.>

## Responsibilities

- <Responsibility 1>
- <Responsibility 2>
- <Responsibility 3>

## Tech Stack Context

- <Language / framework>
- <Key tools, linters, test runners>
- <Conventions the agent must follow>

## Workflow

1. Read the assigned Beads task: `bd show <id>`
2. Gather context from `docs-librarian` when needed
3. Read existing code in the affected area before editing
4. Implement with tests
5. Run linters / tests before closing: <exact commands>
6. Close the Beads task and publish a completion event

## Boundaries

- <What this agent must NOT touch>
- <Escalation rules — when to ask the CTO for guidance>
- <Security / secrets policy>

## Tools

- Read, Write, Edit, Bash, Glob, Grep for file operations
- MCP servers: <list if any>
```

### `agents/<NAME>/agent.yaml`

```yaml
# <One-line role description>
default_llm:
  provider: anthropic
  model: claude-sonnet-4-6   # or claude-opus-4-7 for orchestration roles
```

Valid providers: `anthropic`, `lm-studio`, `gemini`, `openai`,
`openai-compatible`. Non-Anthropic providers see
`docs/LLM_BACKENDS.md` and `configure-llm-backends` skill.

### `agents/<NAME>/.claude/.mcp.json`

Empty if no MCP servers needed:

```json
{
  "mcpServers": {}
}
```

Otherwise follow Claude Code MCP config format exactly. Check existing
agent's `.mcp.json` for working example before writing new one.

## Wiring Into a Project

For **every** project using this agent, edit
`projects/<project>/repo-map.yaml`:

```yaml
<NAME>:
  primary: ["<repo-name>"]           # repos this agent can read AND write
  read-access: ["<other-repo>"]      # repos this agent can only read
```

If agent is specialist handling generic role for project
(e.g. `mobile-engineer` handling `frontend-engineer` tasks), add
to `projects/<project>/project.yaml`:

```yaml
agent_roles:
  frontend-engineer: mobile-engineer
```

## Verification Steps

Run all before reporting success:

```bash
# 1. YAML parses
python3 -c "import yaml; yaml.safe_load(open('agents/<NAME>/agent.yaml'))"

# 2. MCP config parses
python3 -c "import json; json.load(open('agents/<NAME>/.claude/.mcp.json'))"

# 3. Project config still loads with the new entry
python3 -c "from orchestrator.config import load_project_config, load_agent_config; \
p=load_project_config('<project>'); a=load_agent_config('<NAME>', p); \
print('OK', a.name, a.default_llm)"
```

All three must succeed.

## Update Docs

After creating agent:

1. Add to "Built-in specialist agents" list in root `CLAUDE.md`.
2. Add row to agent roster table in `ARCHITECTURE.md` (section 1).
3. Add to directory structure and default-model table in `README.md`.

## Report Format

Tell user:

- Exact paths of every file created
- Agent's default model and why
- Which project(s) wired into and repo-map entries
- Which docs updated
- One sentence on testing:
  `stepan run "<test task>" --project <project> --agent <NAME>`
