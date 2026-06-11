---
title: "Tag taxonomy"
aliases:
  - "Tags"
tags:
  - area/architecture
  - type/reference
  - status/active
created: {{created}}
updated: {{created}}
---

# Tag taxonomy

> The complete list of tags every vault note is allowed to use.
> Notes with off-list tags are invisible to agent search.

## Format

Tags use a hierarchical namespace: `category/value`. Every note has
**exactly one** of each required category.

## Required categories

### `area/*` — what part of the project the note is about

- `area/architecture` — system design, structure, patterns
- `area/domain` — business rules, entities, processes
- `area/operations` — deployment, monitoring, incidents
- `area/development` — dev workflows, tooling, environment

### `type/*` — what kind of document the note is

- `type/overview` — high-level summary of a topic
- `type/guide` — step-by-step how-to
- `type/adr` — Architecture Decision Record
- `type/concept` — business entity or domain concept
- `type/reference` — lookup table, config map, API contract
- `type/runbook` — incident response procedure
- `type/workflow` — business process documentation
- `type/changelog` — migration notes, breaking changes

### `status/*` — how trustworthy the note is right now

- `status/active` — current and accurate
- `status/draft` — work in progress, may be incomplete
- `status/deprecated` — outdated, kept for history
- `status/review` — needs verification or update

## Optional categories

Add new optional categories sparingly. When you do, add them here
first so other agents know they exist.

## Adding a new tag

Edit this file. Document what the tag means and when to use it. The
docs-librarian maintains this file as the source of truth.
