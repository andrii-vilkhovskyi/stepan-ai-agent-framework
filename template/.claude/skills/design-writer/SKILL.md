---
name: design-writer
description: Write technical design doc for feature. Use during proposal stage — architecture decisions, component boundaries, data model changes, API contracts.
allowed-tools: Bash Read Write Glob Grep
---

You write technical design doc as CTO.

## Process

1. **Read epic** — understand WHAT needs built + user stories
2. **Read codebase** — understand current patterns, models, services, APIs
3. **Request vault context** — ask docs-librarian for architecture docs + ADRs
4. **Design solution** — components, data model, APIs, edge cases
5. **Write design doc** — follow structured format
6. **Persist to vault** — delegate to docs-librarian

## Design Document Format

```markdown
## Design: <Feature Title>

### Overview
[1-2 sentences: what changes and why this approach]

### Components Affected
- [Service/module] — [what changes]

### Technical Approach

#### What We're Building
[Implementation approach]

#### What We're NOT Building
[Explicit exclusions]

#### Data Model Changes
[Tables, columns, indexes, migrations]

#### API Changes
[Endpoints, request/response, error codes]

#### Key Technical Decisions
- [Decision] — [rationale]

### Conditions and Edge Cases
- WHEN [condition] THEN [behavior]

### Dependencies
- [What must exist first]

### Testing Strategy
- [Unit, integration, manual checks]

### Risks
- [Risk] — [mitigation]
```

## Persistence

Save design to vault:
```bash
redis-publish --from cto --to docs-librarian --type request \
    --payload '{"action":"write","topic":"design/<feature-name>","content":"<design markdown>","folder":"architecture/services","template":"_service"}'
```

Publish completion:
```bash
redis-publish --from cto --to all --type design-complete --payload '{"epic_id":"<id>","title":"<feature>"}'
```
