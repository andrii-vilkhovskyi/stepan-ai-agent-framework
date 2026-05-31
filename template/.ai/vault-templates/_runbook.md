---
title: "Runbook: {{title}}"
aliases:
  - ""
tags:
  - area/operations
  - type/runbook
  - status/draft
created: {{created}}
updated: {{created}}
related:
  - ""
---

# Runbook: {{title}}

> One-line summary: which alert or symptom this runbook responds to.

## When to use this runbook

Specific symptoms that should trigger reaching for this document. Be precise — generic runbooks get ignored.

## Severity

`P0` / `P1` / `P2` / `P3` — and what each means in this project's incident model.

## Diagnosis

1. **Step name** — what to check, where to check it.

   ```bash
   <command or query>
   ```

   What the healthy output looks like vs. what indicates the problem.

2. **Step name** — …

## Mitigation

The actions to take, in order. Each step should have:

- The command or UI action
- The expected effect
- A check that the effect actually happened
- A rollback if the step makes things worse

## Recovery

How to verify the system is back to normal. What metric or probe confirms health.

## Postmortem checklist

- [ ] Incident logged in `<incident system>`
- [ ] Customer comms sent (if applicable)
- [ ] Postmortem doc started
- [ ] Action items filed as tasks

## Key Rules

- **Do not** <action that makes things worse during this incident>
- **Always** <safety action to take before mitigating>

## See Also

- [[related-runbook]] — adjacent failure mode
