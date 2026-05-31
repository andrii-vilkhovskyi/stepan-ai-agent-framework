# Concept backlog

> Persistent index of fuzzy ideas waiting to go through the concept stage.
> Each row is a one-paragraph stub. When ready to develop, run:
>
> ```
> stepan concept start <slug>
> ```
>
> ...then invoke the `concept-development` skill in a CEO session to
> produce the four owner-facing artifacts (PRD, mockup brief, Canva deck,
> Jira roadmap).
>
> When a concept graduates, move it to the "Approved + shipped" section
> below.

---

## Active concepts (in progress)

_(rows move here when `stepan concept start <slug>` runs)_

## Backlog — not yet started

> Each stub: name, slug suggestion, one-paragraph problem statement,
> primary audience, rough scope hint. Owners do NOT see this file — it's
> pre-PRD.

### Stub template

```markdown
### N. <Idea name>

- **Slug**: <kebab-case>
- **Problem**: <one paragraph>
- **Audience**: <who benefits>
- **Scope hint**: <one line>
- **Source**: <conversation date, trigger>
- **Status**: backlog
```

---

## Approved + shipped concepts

| Slug | Concept folder | PRD link | Owner approved | Shipped POC |
|------|----------------|----------|----------------|-------------|

---

## How to add to this backlog mid-session

1. Append a new section under "Backlog — not yet started"
2. Use the stub template above
3. Don't flesh out — keep intentionally rough. Full development happens
   on `concept start <slug>`.

## How to graduate a backlog item

1. Move stub from "Backlog" to "Active concepts (in progress)"
2. `stepan concept start <slug>` — scaffolds the folder + 4 stubs
3. Invoke `concept-development` skill (CEO agent or main thread)
4. After owner approval: `stepan concept finish <slug>`
5. Update this index: move the row to "Approved + shipped concepts"

## How to abandon a backlog item

1. Delete its section OR move to "Abandoned" with a one-line reason
2. No formal cleanup needed

## Abandoned ideas

_(rows move here when an idea is killed)_
