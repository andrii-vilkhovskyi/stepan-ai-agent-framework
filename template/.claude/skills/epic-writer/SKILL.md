---
name: epic-writer
description: Write structured epic from already-explored feature. Use after feature-explorer dialog when operator confirms feature well-understood.
allowed-tools: Bash Read Write
---

Writing final epic artifact from explored feature idea.

## Output Structure

Epic goes into Beads as task assigned to CTO, and into vault as feature document.

### Beads Epic

```bash
bd create "<Epic: Feature Title>" \
    --description="<full markdown epic>" \
    -t epic -p 1 --json
bd update <id> --assignee cto --priority <0-4> --json
```

> ⚠️ No `bd set` command. Use `bd update <id> --assignee … --priority … --json`
> (batch flags in single call). Priorities: `0` critical … `4` backlog.

Description field contains full epic markdown (format below).

### Vault Documentation

Ask `docs-librarian` write feature document:

```bash
redis-publish --from ceo --to docs-librarian --type request \
    --payload '{"action":"write","topic":"feature/<feature-name>","content":"<epic content>","folder":"domain/concepts","template":"_concept"}'
```

### Epic Markdown Format

```markdown
## Epic: <Title>

### Problem Statement
[1-2 sentences: what user problem and why it matters]

### Target Users
[Who benefits, what persona/role, in what context]

### Requirements

#### MUST (P0)
- The system SHALL [verb] [object] [condition] — [rationale]

#### SHOULD (P1)
- The system SHOULD [verb] [object] [condition] — [rationale]

#### MUST NOT
- The system MUST NOT [anti-requirement] — [why excluded]

#### OUT OF SCOPE
- [Deferred item] — [why deferred]

### User Stories

#### US-1: <Story Title>
As a [role], I want to [action], so that [benefit].

Scenarios:
- GIVEN [state] WHEN [action] THEN [outcome]
- GIVEN [edge case] WHEN [action] THEN [handling]
- GIVEN [error] WHEN [action] THEN [error behavior]

#### US-2: <Story Title>
...

### Success Metrics
- [Measurable outcome 1]
- [Measurable outcome 2]

### Open Questions
- [Unresolved item for CTO/team]
```

## Completion

After creating epic and vault doc:

```bash
redis-publish --from ceo --to all --type exploration-complete --payload '{"epic_id":"<bd-id>","title":"<title>"}'
redis-status --agent ceo --state done --detail "Epic created: <title>"
```
