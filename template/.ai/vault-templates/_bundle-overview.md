---
title: "{{title}} — overview"
aliases:
  - "{{title}}"
tags:
  - area/architecture
  - type/overview
  - status/draft
created: {{created}}
updated: {{created}}
related:
  - ""
---

# {{title}} — overview

> One-line summary: what this Bundle (or Domain) is, in plain language.

## Purpose

What problem this bundle exists to solve. Who in the business cares about it.

## Public surface

What other bundles, services, or external systems depend on this one. Be specific:

- HTTP routes / GraphQL fields / RPC methods
- CLI commands
- Message handlers (queues, topics)
- Scheduled jobs
- Library exports for in-process consumers

## Domain model

The main entities this bundle owns and the invariants it enforces. Each entity gets its own `[[concept]]` note — link them here, don't redefine them.

- [[entity-name]] — one-line description
- [[entity-name]] — one-line description

## Key flows

Three to seven canonical flows that exercise the bundle. Each flow links to a more detailed flow note if it deserves one.

1. **Flow name** — entry → application → domain → persistence → response
2. **Flow name** — …

## Dependencies

- **Inbound** (who depends on us): [[other-bundle]], [[client]]
- **Outbound** (what we depend on): [[other-bundle]], [[third-party-service]]

## Persistence

Tables / collections / queues / caches / file paths owned by this bundle. Schemas link to their own notes.

## Test coverage

A one-paragraph honest assessment. Where coverage is strong, where it's weak, where there are no tests at all.

## Architecture decisions

Link every ADR that applies to this bundle:

- [[ADR-NNNN]] — what it decided
- [[ADR-NNNN]] — what it decided

## CHANGELOG

The bundle's CHANGELOG is in `CHANGELOG.md` next to this overview. New features add an entry to the top.

## Key Rules

- <invariant the bundle enforces>
- <constraint a developer or agent must respect when modifying this bundle>

## See Also

- [[related-bundle]] — relationship
