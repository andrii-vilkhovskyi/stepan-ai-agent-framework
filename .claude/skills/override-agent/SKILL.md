---
name: override-agent
description: Customize existing agent for specific project without modifying base agent. Use when user asks to "override the <X> agent for <project>", "add project-specific instructions to <agent>", "make the backend agent use Go instead of Python for this project", "replace the CTO prompt for project Y", or any request that specializes existing agent for one project only.
---

# Skill: Override an Agent for a Project

## When to Use

User wants existing agent to behave differently on **one specific
project**, without changing base definition in `agents/<name>/`.

Examples:

- "For this project, backend-engineer should always use pgvector"
- "Replace CTO prompt for project-x — we don't use Beads there"
- "Add project-specific conventions to docs-librarian for our internal wiki"

If change should apply to **every** project, wrong skill
— edit `agents/<name>/CLAUDE.md` directly instead.

## Three Override Mechanisms

Pick narrowest one that fits.

### 1. Append to prompt (most common)

Add project-specific context **on top of** agent's base CLAUDE.md.
Agent keeps all original instructions and also reads yours.

Create or edit:

```
.ai-overrides/agents/<NAME>/CLAUDE.md
```

Example content:

```markdown
## Project-Specific Conventions

- All search queries use pgvector's `<=>` operator for cosine similarity
- Embedding dimensions: 1536 (OpenAI text-embedding-ada-002)
- Cache search results in Redis for 5 minutes
- All new endpoints need OpenAPI descriptions
```

Framework appends this file to base prompt automatically.

### 2. Replace prompt entirely

Use only when base prompt fundamentally wrong for this
project (e.g. need Go engineer instead of Python one).

Create:

```
.ai-overrides/agents/<NAME>/CLAUDE.md
```

With `# REPLACE` on line 1:

```markdown
# REPLACE

# Backend Engineer (Go)

You are a senior Go engineer working on our gRPC microservices...
```

`# REPLACE` directive tells loader to discard base prompt.

### 3. Route generic role to specialist

If another agent already implements what you want for this project,
don't duplicate — route role in `projects/<project>/project.yaml`:

```yaml
agent_roles:
  backend-engineer: php-symfony-engineer
```

Now every Beads task assigned to `backend-engineer` on this project
handled by `php-symfony-engineer` with its own prompt, skills, and model.
Base `backend-engineer` untouched.

## Also Consider

- **Project-specific skills** → use `add-project-skill` skill.
- **Project-specific LLM backend** → use `change-agent-model` or
  `configure-llm-backends` skill.

## Preconditions

1. Confirm **project name** and **agent name**.
2. Confirm whether change is **additive** (mechanism 1, usually) or
   **replacing** (mechanism 2, rare) or **routing** (mechanism 3).
3. Check whether `.ai-overrides/` exists in this repo — standard
   location when framework installed into project via
   `stepan install`. If framework running directly from
   this repo, override path may be `projects/<project>/overrides/`
   instead — ask user.

## Verification Steps

```bash
# Confirm the override file exists and parses as Markdown (no broken front matter)
test -f .ai-overrides/agents/<NAME>/CLAUDE.md

# For mechanism 3 (routing):
python3 -c "from orchestrator.config import load_project_config; \
p=load_project_config('<project>'); print(p.resolve_agent('<role>'))"
# should print the specialist name
```

## Report Format

Tell user:

- Which mechanism used and why
- Exact path of file created or edited
- Whether base agent was touched (it shouldn't be)
- Which agent(s) this change affects, on which project(s)
- Whether they need restart anything (no — changes loaded at next spawn)
