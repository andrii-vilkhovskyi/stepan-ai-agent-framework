---
name: create-agent
description: Scaffold a new agent role in the framework. Use when the user asks to "create a new agent", "add an agent for <X>", "we need a <role> agent", or "make an agent that handles <Y>". Produces a Claude Code subagent file at .claude/agents/<name>.md and wires it into .ai/config.yaml.
---

# Skill: Create a New Agent

## When to Use

User wants new agent role. Examples:

- "Create a devops agent that handles Terraform and ArgoCD"
- "We need a mobile-engineer agent for Swift + Kotlin"
- "Add a security-reviewer agent"

## Preconditions

1. Confirm **agent name** (kebab-case, e.g. `mobile-engineer`). Ask if unclear.
2. Confirm **stage**: `design` (Stage 1 orchestration) or `implementation`
   (Stage 2 specialist).
3. Confirm **model**. Rule: orchestration/design/high-stakes review → `opus`;
   execution → `sonnet`; cheap triage/lookups → `haiku`. Use aliases, not
   pinned ids, unless reproducibility is required.
4. Confirm which **repo(s)** it works in (names from `repos:` in
   `.ai/config.yaml`).
5. Confirm whether it needs **MCP servers** (context7, playwright, database,
   …) and whether it should be **read-only** (reviewer roles).

If user didn't specify, use `AskUserQuestion` (if available) or ask inline.

## Files to Create / Edit

Exactly two places — Stepan reads the same files Claude Code reads:

### 1. `.claude/agents/<name>.md` (create)

Claude Code subagent format: YAML frontmatter + role prompt body.

```markdown
---
name: <name>
description: <when the CTO/CEO should dispatch this agent — one sentence, specific>
tools: Read, Edit, Write, Bash, Grep, Glob, LSP, mcp__plugin_context7_context7__*, mcp__context7__*
mcpServers: context7
model: sonnet
skills: <comma-separated skill slugs this agent may use, or omit>
---

# Role: <Role Title>

You are the <role> specialist. <1-2 sentences: what it does, why it exists.>

## What you do
- <Responsibility 1>
- <Responsibility 2>

## What you do not do
- <Boundaries — what it must NOT touch>
- <Escalation rule — when to return to the CTO instead of pushing on>

## Task protocol
1. Read the dispatched task body: context, acceptance criteria, files of interest.
2. Use LSP for code navigation; reserve Read/Grep for non-code files.
3. Implement with tests; run project linters/tests before returning.
4. Append a `## Result` section to the task file: files changed, tests run, issues.
5. If blocked, append a `## Blocker` section and return — never guess.
```

For **read-only reviewer roles** (QA / security / performance style):
- `tools: Read, Bash, Grep, Glob` — no Edit/Write
- add `permission-mode: plan` to enforce read-only at the harness level

### 2. `.ai/config.yaml` (edit)

```yaml
agents:
  <name>:
    stage: implementation     # or design
    repo: app                 # name from repos:
    model: sonnet
    # extra_repos: [frontend] # repos exposed via --add-dir
    # base_url / api_key_env  # only for non-Anthropic backends
```

MCP servers live in `.ai/mcp.claude.json` — if the agent needs a server not
already declared there, use the `wire-mcp-server` skill.

## Verification

```bash
python3 -c "import yaml; yaml.safe_load(open('.ai/config.yaml'))"
stepan doctor          # checks agent file exists, skills resolve, model id sane
```

Both must succeed.

## Report Format

Tell user:

- Exact paths of every file created/edited
- The agent's stage, model (and why), tools allowlist
- `stepan doctor` output
- How to use it: assign tasks with `assignee: <name>`, or dispatch via Task
  from a CTO session
