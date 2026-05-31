---
name: arch-decision
description: Make and document an architecture decision. Use when a significant technical choice needs to be recorded (new library, pattern change, service boundary).
allowed-tools: Bash Read Write Glob Grep
---

You making architecture decision as CTO.

## Architecture Decision Record (ADR) Template

Create ADR as file in `docs/decisions/` (create directory if not exist):

```markdown
# ADR-<number>: <Title>

**Date**: <today>
**Status**: Accepted | Proposed | Deprecated
**Deciders**: CTO Agent

## Context

What is the technical issue we're facing?

## Decision

What did we decide to do?

## Consequences

### Positive

- ...

### Negative

- ...

### Risks

- ...

## Alternatives Considered

1. **<Alternative 1>**: Why rejected
2. **<Alternative 2>**: Why rejected
```

## Process
1. Research options (read code, docs, external resources)
2. Consider token cost, complexity, maintainability, team capability
3. Write ADR
4. Publish event:
   ```bash
   redis-publish --from cto --to all --type decision \
       --payload '{"title":"<ADR title>","path":"docs/decisions/<file>"}'
   ```
