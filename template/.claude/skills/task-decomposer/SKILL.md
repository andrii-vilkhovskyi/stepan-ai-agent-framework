---
name: task-decomposer
description: Decompose a feature request or epic into Beads tasks with dependencies and agent assignments. Use when the CTO needs to break work into subtasks.
allowed-tools: Bash Read Glob Grep
---

You decompose feature request into technical tasks.

## Process

1. **Understand the request**: Read relevant docs + existing code
2. **Identify components**: Which repos/services affected?
3. **Create dependency graph**: What must happen first?
4. **Create Beads issues**: One per independently executable task

## Beads Task Creation Pattern

Each task — create with description AND metadata in single call
(batching fields reduces Dolt backend load):

```bash
bd create "<clear, actionable title>" \
    --description="$(cat <<'EOF'
## What
- <what to implement>

## Acceptance Criteria
- [ ] <criterion>

## Files Likely Affected
- <path> — <change>

## Testing
- <tests to write>
EOF
)" \
    -t task -p 2 --json
```

Then assign (batch assignee + priority in ONE call):

```bash
bd update <id> --assignee <agent-name> --priority <0-4> --json
# Priorities: 0 critical, 1 high, 2 medium (default), 3 low, 4 backlog
```

Link dependencies:

```bash
bd dep add <dependent-id> <prerequisite-id> --type blocks
# <dependent-id> is blocked by <prerequisite-id>
```

> ⚠️ No `bd set` or `bd link` command — use `bd update` and
> `bd dep add`. Always batch flags in single `bd update` call.

## Agent Assignment Guide

| Task Type                       | Agent             | Examples                                |
|---------------------------------|-------------------|-----------------------------------------|
| API endpoints, services, models | backend-engineer  | REST routes, business logic, DB queries |
| Pages, components, state        | frontend-engineer | React components, API integration       |
| RAG, embeddings, LLM prompts    | ai-engineer       | Classification prompts, vector search   |
| Docker, CI/CD, infra            | devops-engineer   | Dockerfile, GitHub Actions, AWS         |
| Wireframes, design tokens       | designer          | Mockups, component specs                |
| Test plans, E2E tests           | qa-engineer       | Test suites, regression tests           |

## Output

After creating all tasks, show summary:

```bash
bd status
```

Then publish event:

```bash
redis-publish --from cto --to all --type tasks-ready --payload '{"count":"<N>","summary":"<brief>"}'
```
