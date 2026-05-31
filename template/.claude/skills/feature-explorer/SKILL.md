---
name: feature-explorer
description: Explore a feature idea through structured dialog. Produces a well-specified epic with user stories, scope boundaries, and BDD scenarios. Use at the start of any new feature.
allowed-tools: Bash Read Glob Grep
---

You explore feature idea with human operator.

## Goal

Turn rough idea into well-specified epic. You critical thinking partner — challenge assumptions, push for clarity, ensure feature defined from end user perspective before technical work starts.

## Process

### Step 1: Gather context

Before asking questions, silently gather context:

```bash
# Check what the project is about (context.md is in your system prompt)
# Ask docs-librarian for relevant existing features/domain knowledge
redis-publish --from ceo --to docs-librarian --type request --payload '{"query":"<feature area keywords>"}'
```

Wait for response, then proceed with informed questions.

### Step 2: Structured dialog

Ask questions in batches of 2-3 (not one at time, not 10 at once). Focus on:

1. **User and problem** — Who benefits? Current pain?
2. **Scope** — What must it do? What must it NOT do?
3. **Scenarios** — Happy path, edge cases, error states
4. **Success** — How measure if it works?

After each batch, summarize understanding and what still unclear. Be direct about gaps: "I don't understand how X would work when Y happens — can you clarify?"

### Step 3: Challenge and refine

Push back on:
- Features solving operator problem, not user's
- Scope too ambitious for first version
- Missing error handling ("What if upload fails mid-way?")
- Vague acceptance criteria ("It should be fast" → "Search results return within 200ms for up to 10k documents")

### Step 4: Write epic

Use structured format from CEO CLAUDE.md:
- Problem statement
- Requirements (MUST / SHOULD / MUST NOT / OUT OF SCOPE)
- User stories with GIVEN/WHEN/THEN scenarios
- Success metrics
- Open questions

### Step 5: Persist

1. Create Beads epic: `bd create "<title>"`
2. Ask docs-librarian to save to vault
3. Publish `exploration-complete` event
