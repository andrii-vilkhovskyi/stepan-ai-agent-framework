---
name: jira-ticket-creation
description: Create a Jira ticket using the Atlassian MCP. Handles issue type, components, priority, story points estimation, and status transitions. Project-specific values (project key, cloud id, custom field IDs, transition map) are read from `.ai/config.yaml` under `jira:` — DO NOT hardcode them in this skill.
license: MIT
metadata:
  author: stepan-ai
  version: "1.0"
---

Create a Jira ticket via the Atlassian MCP, parameterised by the project's
`.ai/config.yaml` so the same skill works across any Jira Cloud instance and
any board.

---

## Required configuration

The project must define a `jira:` block in `.ai/config.yaml`. Example shape:

```yaml
jira:
  site: ${JIRA_SITE}                 # e.g. "your-tenant"  (the *.atlassian.net subdomain)
  project_key: ${JIRA_PROJECT_KEY}   # e.g. "ENG"
  default_components: []             # always included on every ticket (may be empty)
  custom_fields:
    story_points: customfield_XXXXX  # discover via /rest/api/3/field for your instance
    sprint:       customfield_YYYYY  # optional; omit to never set sprint
  workflow:
    # Multi-step transition path used by `transition_to: in_progress`.
    # Discover IDs once via `getTransitionsForJiraIssue` and pin them here.
    to_in_progress:
      - { from: "Backlog",  to: "Selected",   id: "21" }
      - { from: "Selected", to: "In Progress", id: "31" }
    require_assignee_before: "In Progress"
  title_format: "[{category}][{module}] {summary}"   # imperative summary
```

**If no `jira:` block exists, abort the skill and return `tracker: null`
with a short note in the calling design doc's "Open questions" so a human
can create the ticket manually.** Never hardcode site names, account IDs,
or custom field IDs.

---

## Input

A description of the work. May include hints about issue type, urgency,
and scope. The caller (usually the CTO) should pass:

- one-paragraph description
- desired issue type (or "auto" — let the skill pick from §2)
- affected modules / components
- estimated story points (or "auto" — let the skill estimate per §6)

## Steps

### 1. Gather ticket context

If the caller did not provide enough detail, ask:

- What is the work about? (brief description)
- Which area/module is affected?
- Bug fix, new feature, improvement, or research?
- Specific urgency/priority? (default: Medium)

Do NOT proceed without understanding scope — it is needed for estimation
and issue-type selection.

### 2. Determine issue type

| Context | Typical Jira `issueTypeName` |
|---------|------------------------------|
| Small, distinct piece of work | `Task` |
| Improving / refactoring existing functionality | `Improvement` |
| Building new feature from scratch | `New Feature` |
| Something broken, incorrect behaviour | `Bug` |
| Investigation, analysis, spike | `Research` |
| Large multi-ticket initiative | `Epic` |
| Subtask of an existing ticket | `Sub-task` |
| Functionality expressed as a user goal | `Story` |
| Requires investigation + estimation before dev | `Estimate` |
| Project-management task | `PM Task` |
| Testing / QA task | `QA` |
| Design-related task | `Design` |

The exact issue-type names available depend on the Jira project's scheme.
If creation fails with `"Specify a valid issue type"`, list valid types
via the Atlassian MCP and ask the caller to pick.

### 3. Build the ticket title

Apply `jira.title_format` from config. The default `[{category}][{module}]
{summary}` produces e.g. `[BE][AUTH] Add refresh-token rotation`.

Suggested category prefixes (override per project as needed):

- `[BE]` — Backend
- `[FE]` — Frontend
- `[DEVOPS]` — Infrastructure, CI/CD
- `[QA]` — Testing
- `[DB]` — Database / schema

`{module}` should be the affected bundle / package / domain in short form.
`{summary}` must be imperative mood and concise.

### 4. Select components

Choose 1-3 components based on the affected area. Always append
`jira.default_components` from config. If a `Project` component is
required for every ticket on the board, declare it in
`default_components` — do NOT hardcode it here.

### 5. Set priority

Default: **Medium**. Override only if the caller explicitly specifies:
`Highest` / `High` / `Medium` / `Low` / `Lowest`.

### 6. Estimate story points

Fibonacci scale, factoring in AI-assisted implementation
(~30-50% reduction vs unaided manual work):

| Points | Meaning | Examples |
|--------|---------|----------|
| 1 | Non-coding task | Documentation, config tweak, grooming |
| 2 | Very easy | Typo, one-line change, simple rename |
| 3 | Less than a day | Standard bugfix, small feature, focused refactor |
| 5 | ~1 day | Multi-file feature, moderate complexity |
| 8 | 2-3 days | Cross-module feature, significant refactor |
| 13 | ~1 week | Large feature, architectural change, new module |

Consider: files affected, new tests needed, cross-module deps, DB
migrations, AI-agent acceleration.

### 7. Set default fields

- `Story Points` (using `jira.custom_fields.story_points` from config): from §6
- Any project-specific defaults declared in `jira.defaults` in config

### 8. Discover the Jira environment

Resolve at runtime via the Atlassian MCP — never hardcode:

a. **Cloud ID** — call `getAccessibleAtlassianResources`; pick the entry
   whose `name` matches `jira.site` from config, use its `id` (UUID).
b. **Assignee account ID** — call `atlassianUserInfo` for the current
   user, or look up another user via `getAtlassianUserInfo` by email.

Sprint field is **not set** unless `jira.custom_fields.sprint` is
declared AND the caller explicitly requests it.

### 9. Create the ticket

Call `createJiraIssue` with:

- `cloudId`: from §8a
- `projectKey`: `jira.project_key` from config
- `issueTypeName`: from §2
- `summary`: from §3
- `description`: markdown body (set `contentFormat: "markdown"`)
- `additional_fields`:
  - `priority`: `{"name": <priority>}`
  - `components`: array of `{"name": "..."}` objects
  - `<jira.custom_fields.story_points>`: plain number (e.g. `5`)

Field-format rules:

- Story Points is a plain number, not an object.
- Components is an array of `{"name": "..."}` objects.
- Priority is a `{"name": "..."}` object.

### 10. Assign and transition

Walk `jira.workflow.to_in_progress` step by step using
`transitionJiraIssue`. Before performing any transition listed in
`jira.workflow.require_assignee_before`, call `editJiraIssue` with
`assignee: {"accountId": <from §8b>}` — Jira validators commonly require
an assignee on "In Progress".

### 11. Report back

Return to the caller:

- Ticket key (e.g. `ENG-1234`) and URL
- Title
- Issue Type
- Components
- Priority
- Story Points (with brief justification)
- Final status

## Guardrails

- Never create a ticket without confirming scope with the user first
  (unless the caller explicitly says "auto-create").
- Never hardcode cloud IDs, account IDs, project keys, custom field IDs,
  or transition IDs in this skill — read every value from `.ai/config.yaml`.
- Default priority is Medium; do not raise it without an explicit reason.
- Always estimate story points; do not skip.
- Do not set the sprint field unless `jira.custom_fields.sprint` is
  declared in config AND the caller asked for it.
- If a parent epic is mentioned or obvious, set the `parent` field.
- If a fix version is mentioned, set the `fixVersions` field.

## Known pitfalls

- Story Points custom field IDs differ per Jira instance — always
  resolve from `jira.custom_fields.story_points` in config.
- Jira workflows commonly enforce multi-step transition paths (you
  cannot jump straight Backlog → In Progress). Pin the discovered
  transition IDs in `jira.workflow.to_in_progress`.
- "In Progress" transitions usually validate that an assignee is set —
  always assign before the final transition (see §10).
- Issue-type names are scheme-specific (e.g. `Improvement` vs
  `Improve Task`). On `"Specify a valid issue type"`, list valid types
  via the MCP and ask the caller to pick.
