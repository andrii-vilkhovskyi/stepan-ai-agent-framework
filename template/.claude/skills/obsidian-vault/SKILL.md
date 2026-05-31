---
name: obsidian-vault
description: Read, write, search, and manage notes in project's Obsidian knowledge database. MUST be used by docs-librarian for ALL vault interactions.
license: MIT
metadata:
  author: tidly-framework
  version: "2.0"
---

Interact with project's Obsidian vault. **Only** sanctioned way for agents to read/write vault. docs-librarian agent MUST invoke this skill for every vault operation — no direct file manipulation outside these conventions.

---

**Vault Root**: Environment variable `$VAULT_PATH` points at vault on disk. Set in `.ai/.env` (gitignored) — framework loads that file into process environment at config-load time, variable available when skill runs. Example:

```
# .ai/.env
VAULT_PATH=/Users/you/Documents/knowledge-vault
```

If `$VAULT_PATH` unset, stop and tell calling agent vault not configured. Never guess path or fall back to default.

## Folder Structure

Vault mirrors a **three-level product hierarchy**:

```
Product  ──►  Project (microservice / monolith / scoped repo)  ──►  Bundle (monolith) | Domain (microservice)
```

Cross-project knowledge lives at vault root. Project-specific knowledge under `projects/<project>/`, inside each project the next level reflects code organisation (Bundles for monoliths, Domains for microservices, or another grouping).

```
<vault-root>/
├── _index/                       # Master indexes — agents start searches here
│   ├── MOC.md                    # Map of Content — top-level entry point (lists every Project)
│   ├── tags.md                   # Canonical tag taxonomy with descriptions
│   └── glossary.md               # Domain terms and their definitions
│
├── architecture/                 # PRODUCT-WIDE technical knowledge (cross-project)
│   ├── services/                 # Shared / platform services
│   ├── integrations/             # External systems (APIs, third-party services)
│   └── infrastructure/           # Docker, CI/CD, cloud, deployment decisions
├── domain/                       # PRODUCT-WIDE business domain knowledge
│   ├── concepts/                 # Business entities shared across projects
│   ├── workflows/                # End-to-end business processes
│   └── decisions/                # ADRs that apply to the whole product
├── guides/                       # PRODUCT-WIDE how-to operational knowledge
│   ├── development/              # Dev setup, local env, debugging
│   ├── deployment/               # Deploy procedures, rollbacks
│   └── troubleshooting/          # Known issues and fixes
├── runbooks/                     # PRODUCT-WIDE step-by-step incident response
├── references/                   # PRODUCT-WIDE lookup tables, config maps, API contracts
│
├── projects/                     # ONE FOLDER PER PROJECT — second level of the hierarchy
│   ├── _README.md                # Lists every project with a one-line description
│   │
│   ├── <project-monolith>/       # Example: a monolithic project
│   │   ├── _README.md            # Project overview, links into the bundles
│   │   ├── overview.md           # Top-level project note (purpose, stack, repos)
│   │   ├── decisions/            # Project-scoped ADRs
│   │   ├── CHANGELOG.md          # Project-level changelog (rolls up bundle changes)
│   │   └── bundles/              # Third level of the hierarchy
│   │       ├── _README.md
│   │       ├── <bundle-name>/
│   │       │   ├── _README.md
│   │       │   ├── <bundle-name>-overview.md
│   │       │   ├── concepts/
│   │       │   ├── services/
│   │       │   └── CHANGELOG.md  # Per-Bundle changelog (most granular)
│   │       └── <other-bundle>/...
│   │
│   └── <project-microservices>/  # Example: a microservices project
│       ├── _README.md
│       ├── overview.md
│       ├── decisions/
│       ├── CHANGELOG.md
│       └── domains/              # Third level of the hierarchy
│           ├── _README.md
│           ├── <domain-name>/
│           │   ├── _README.md
│           │   ├── <domain-name>-overview.md
│           │   ├── concepts/
│           │   ├── services/
│           │   └── CHANGELOG.md  # Per-Domain changelog (most granular)
│           └── <other-domain>/...
│
└── templates/                    # Note templates (never edit directly)
    ├── _service.md
    ├── _concept.md
    ├── _adr.md
    ├── _guide.md
    ├── _runbook.md
    ├── _reference.md
    ├── _bundle-overview.md       # Overview note for a Bundle/Domain
    └── _changelog-entry.md       # Stamp for new CHANGELOG entries
```

### How to choose the right level

| Knowledge applies to…                                   | Put it under…                                          |
|---------------------------------------------------------|--------------------------------------------------------|
| Every project in the product                            | `architecture/` `domain/` `guides/` (vault root)       |
| One whole project, no specific Bundle/Domain            | `projects/<project>/` (overview, decisions)            |
| One specific Bundle (monolith) or Domain (microservice) | `projects/<project>/{bundles\|domains}/<name>/`        |

**Can't pick level = don't understand change yet.** Stop, reread diff or ask implementing agent — don't guess.

**Rules:**

- Every folder MUST have `_README.md` describing purpose and listing contents
- Notes go in most specific folder that fits. When ambiguous, prefer `domain/` for business knowledge, `architecture/` for technical decisions
- Never nest deeper than 3 levels from vault root
- File names: `kebab-case.md` — no spaces, no uppercase, no special characters

## Note Format

Every note MUST have YAML frontmatter. Non-negotiable — agents rely on frontmatter for search and filtering.

```yaml
---
title: "Human-readable title"
aliases:
  - "Alternative name agents might search for"
  - "Abbreviation or acronym"
tags:
  - area/architecture      # Area tag (required, exactly one)
  - type/guide             # Type tag (required, exactly one)
  - status/active          # Status tag (required, exactly one)
created: 2026-04-06
updated: 2026-04-06
related:
  - "[[other-note]]"       # Wiki-links to related notes
---
```

### Required Frontmatter Fields

| Field     | Required        | Format             | Purpose                                              |
|-----------|-----------------|--------------------|------------------------------------------------------|
| `title`   | Always          | String             | Human-readable, searchable title                     |
| `aliases` | When applicable | List of strings    | Alternative names agents might search for            |
| `tags`    | Always          | List               | Must include area/*, type/*, status/* (see taxonomy) |
| `created` | Always          | YYYY-MM-DD         | Creation date                                        |
| `updated` | Always          | YYYY-MM-DD         | Last modification date                               |
| `related` | When applicable | List of wiki-links | Cross-references to other notes                      |

### Tag Taxonomy

Tags use **hierarchical namespace** format: `category/value`.

**Area tags** (exactly one per note):

- `area/architecture` — System design, structure, patterns
- `area/domain` — Business rules, entities, processes
- `area/operations` — Deployment, monitoring, incidents
- `area/development` — Dev workflows, tooling, environment

**Type tags** (exactly one per note):

- `type/overview` — High-level summary
- `type/guide` — Step-by-step how-to
- `type/adr` — Architecture Decision Record
- `type/concept` — Business entity or domain concept
- `type/reference` — Lookup table, config map, API contract
- `type/runbook` — Incident response procedure
- `type/workflow` — Business process documentation
- `type/changelog` — Migration notes, breaking changes

**Status tags** (exactly one per note):

- `status/active` — Current and accurate
- `status/draft` — Work in progress, may be incomplete
- `status/deprecated` — Outdated, kept for history
- `status/review` — Needs verification or update

### Note Body Structure

After frontmatter, notes follow this structure:

```markdown
# {title}

> One-line summary that an agent can use to decide relevance without reading the full note.

## Context

Why this note exists. What problem or question it addresses.

## Content

The actual knowledge. Use:

- [[wiki-links]] for cross-references to other vault notes
- `backtick code` for class names, methods, file paths
- Code blocks with language tags for examples
- Tables for structured data

## Key Rules

Bulleted list of hard constraints — things that MUST or MUST NOT be done.
Agents extract these for quick decision-making.

## See Also

- [[related-note-1]] — why it's related
- [[related-note-2]] — why it's related
```

**Not every section mandatory.** Use what's relevant. One-line summary after title ALWAYS required — agent's first filter.

## Operations

### 1. SEARCH — Finding relevant notes

**Always start with index:**

1. Read `_index/MOC.md` — Map of Content links to all top-level areas
2. Use frontmatter tags to narrow: grep for `tags:.*area/architecture` to find all architecture notes
3. Use aliases: grep for search term in `aliases:` frontmatter fields
4. Use wiki-links: follow `[[links]]` in related notes to discover connected knowledge

**Search commands (token-efficient):**

```bash
# Find notes by tag (use Grep tool, not bash grep)
# Pattern: tags:.*area/architecture
# Path: $VAULT_PATH

# Find notes by alias
# Pattern: aliases:.*search-term
# Path: $VAULT_PATH

# Find all notes of a type
# Pattern: type/adr
# Path: $VAULT_PATH

# Full-text search (last resort)
# Pattern: search phrase
# Path: $VAULT_PATH
```

**Search priority order:**

1. MOC → folder README → specific note (structured navigation)
2. Tag-based search (when you know domain area)
3. Alias-based search (when searching by term/abbreviation)
4. Full-text search (last resort — costs more tokens)

### 2. READ — Extracting knowledge from notes

1. Read frontmatter first — check `status` tag. Skip `status/deprecated` unless explicitly asked
2. Read one-line summary — decide relevance before reading full body
3. Extract from `## Key Rules` first — hard constraints agents need
4. Follow `## See Also` links if current note doesn't fully answer query
5. Always return note path so caller can read more if needed

### 3. WRITE — Creating new notes

1. **Pick template**: Copy from `templates/_<type>.md` matching note type
2. **Pick folder**: Use folder structure above — most specific folder that fits
3. **Fill frontmatter**: ALL required fields. Set `status/draft` for new notes
4. **Write body**: Follow note body structure. One-line summary mandatory
5. **Add wiki-links**: Link to related existing notes using `[[note-name]]` syntax
6. **Update target notes**: Add backlink in `related:` frontmatter of linked notes
7. **Update folder README**: Add new note to folder's `_README.md`
8. **Update MOC**: If first note in new area, add to `_index/MOC.md`
9. **Set `updated` date**: Always set to today's date

**File naming:** Derive from title. `"Document Classification Pipeline"` → `document-classification-pipeline.md`

### 4. UPDATE — Modifying existing notes

1. Read current note fully before editing
2. Update `updated:` date in frontmatter
3. If change significant, update one-line summary
4. If adding new cross-references, update `related:` in both notes (bidirectional)
5. If note's scope changed, verify tags still accurate
6. Never change `created:` date

### 5. DELETE / DEPRECATE

- **Prefer deprecation over deletion.** Set `status/deprecated` and add note at top explaining why
- Before deleting: search vault for `[[note-name]]` to find all backlinks — update or remove them
- Remove entry from folder `_README.md` and `_index/MOC.md` if applicable

### 6. CHANGELOG (per Bundle / Domain)

After every fully-completed feature, append entry to **CHANGELOG.md of every affected Bundle/Domain**. No central `changelog/` folder — each Bundle/Domain owns its own history, where engineers and agents look first when asking "what changed in this area lately?".

**Where:**

```
projects/<project>/bundles/<bundle>/CHANGELOG.md     # monolith
projects/<project>/domains/<domain>/CHANGELOG.md     # microservice
```

If change spans several Bundles/Domains, append **same entry** to each one's CHANGELOG (optionally roll up to `projects/<project>/CHANGELOG.md` too).

**Entry format** (most recent at TOP):

```markdown
## [YYYY-MM-DD] <Feature title>  (epic <epic-id>)

**Summary:** One sentence — what the user-visible change is.

**Changes:**
- Added: <new public API / component / table>
- Modified: <changed behaviour, with old → new contract if it's breaking>
- Removed: <deleted thing>

**Tasks:** <task-id-1>, <task-id-2>, ...
**Notes touched:** [[<bundle>-overview]], [[<concept-note>]], ...
**Migration / breaking:** <none | description + remediation>
```

**Rules:**

- One entry per feature, not per task. Per-task entries create noise nobody reads
- Reference epic id and every closed sibling task id so entry auditable
- Use wiki-links for affected notes — never raw paths
- If feature introduces brand new Bundle/Domain, scaffold its `CHANGELOG.md` from template before writing first entry

## Guardrails

- **ALWAYS use this skill** for any vault read or write — no direct file manipulation
- **ALWAYS include frontmatter** — notes without frontmatter invisible to agent search
- **ALWAYS include one-line summary** after title — agents use for relevance filtering
- **ALWAYS use wiki-links** `[[note-name]]` for cross-references, not relative file paths
- **ALWAYS update `updated:` date** when modifying note
- **ALWAYS update bidirectional links** — if A links to B, B should link back to A in `related:`
- **NEVER nest folders deeper than 3 levels** from vault root
- **NEVER create notes outside defined folder structure** — if new category needed, propose first
- **NEVER leave orphan notes** — every note must be reachable from MOC via links or folder READMEs
- **NEVER use spaces in file names** — always `kebab-case.md`
- **NEVER edit templates directly** — copy them, then fill in

## Known Pitfalls

- Obsidian wiki-links use `[[file-name]]` without `.md` extension and without folder paths — Obsidian resolves by file name. Use bare name: `[[document-classification-pipeline]]`, not `[[architecture/services/document-classification-pipeline.md]]`
- When grepping for tags, YAML frontmatter uses indented list format (`  - tag/value`), so match with flexible whitespace
- `.obsidian/` directory = Obsidian's internal config — never read or write files there
- Git: vault is separate git repo. Commits to vault separate from main project repos
- Large notes (>500 lines) hard for agents to parse — split into linked sub-notes
- Aliases key to discoverability — add every abbreviation, acronym, alternative name you can think of
