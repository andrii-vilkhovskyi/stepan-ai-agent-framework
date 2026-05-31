---
slug: {{slug}}
title: {{title}}
status: draft
created: {{created}}
---

# {{title}}

> **CEO doc** — user scenarios, conditions, and behaviors. The "what
> behavior we're committing to" doc. Goes hand in hand with
> ``proposal.md`` (the case for change) and ``design.md`` (the
> technical approach).

## Audience
<who benefits, and what they can do after this ships>

## Success metric
<how we'll know this worked, in user-visible / business terms>

## Scenarios
<numbered behavioral scenarios. BDD-style is encouraged but not
required. Each scenario should be testable.>

1. **<scenario name>**
   - Given: <starting state>
   - When: <user action>
   - Then: <observable outcome>

## Out of scope
- <behavior the user might expect that this feature explicitly does not deliver>

## Open questions
- <behavioral ambiguities for the CEO to resolve with the user>

## Tasks
<the CTO writes one task file per implementation unit under ./tasks/.
Stage 2 (`stepan feature build {{slug}}`) dispatches each ready
task via the CTO's interactive build session.>
