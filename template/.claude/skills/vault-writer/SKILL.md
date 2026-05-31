---
name: vault-writer
description: Create or update notes in the Obsidian vault following all conventions. Use when new knowledge needs to be captured.
allowed-tools: Bash Read Write Edit Glob Grep
---

Write to Obsidian vault. Follow obsidian-vault skill conventions strictly.

## Pre-Write Checklist

1. Note on topic exist? Search first (use vault-search skill)
2. If yes → UPDATE existing note (no duplicates)
3. If no → CREATE new note following this process

## Create Process

### 1. Choose template

Read appropriate template from `$VAULT_PATH/templates/`:

- `_service.md` for architecture/services
- `_concept.md` for domain/concepts
- `_adr.md` for domain/decisions
- `_guide.md` for guides
- `_runbook.md` for runbooks
- `_reference.md` for references

### 2. Choose location

Match note content to folder structure:

- System design → `architecture/`
- Business rules → `domain/concepts/`
- Business processes → `domain/workflows/`
- Architecture decisions → `domain/decisions/`
- How-to → `guides/`
- Incident response → `runbooks/`
- Lookup/config → `references/`

### 3. Fill frontmatter (ALL fields required)

```yaml
---
title: "Clear, searchable title"
aliases:
  - "Every abbreviation, acronym, alternative name"
tags:
  - area/<architecture|domain|operations|development>
  - type/<overview|guide|adr|concept|reference|runbook|workflow|changelog>
  - status/draft
created: <today YYYY-MM-DD>
updated: <today YYYY-MM-DD>
related:
  - "[[existing-related-note]]"
---
```

### 4. Write body

```markdown
# {title}

> One-line summary (MANDATORY — agents use this for relevance filtering)

## Context
Why this note exists.

## Content
The actual knowledge.

## Key Rules
- Hard constraint 1
- Hard constraint 2

## See Also
- [[related-note]] — why related
```

### 5. Post-write updates (MANDATORY)

1. Add backlink in each `[[linked-note]]`'s `related:` frontmatter
2. Add entry to folder's `_README.md`
3. If new area, add to `_index/MOC.md`
4. If new tag, add to `_index/tags.md`
5. If new term, add to `_index/glossary.md`

## File Naming

- Derive from title: `"Document Classification Pipeline"` → `document-classification-pipeline.md`
- Always kebab-case, no spaces, no uppercase, no special characters
