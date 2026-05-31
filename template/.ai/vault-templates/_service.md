---
title: "{{title}}"
aliases:
  - ""
tags:
  - area/architecture
  - type/overview
  - status/draft
created: {{created}}
updated: {{created}}
related:
  - ""
---

# {{title}}

> One-line summary that an agent can use to decide relevance without reading the full note.

## Context

What this service is, where it lives in the system, why it exists.

## Content

### Responsibilities

What this service owns. Be specific — if it's "user authentication", say which parts (password verification, session minting, token refresh, …) and which parts it doesn't own.

### Public API

Endpoints, messages, scheduled jobs, library entry points. Each with one line on what it does.

### Data ownership

Tables, collections, queues, caches owned by this service. Schemas live in their own notes — link them.

### Dependencies

- Inbound: who calls this service
- Outbound: what this service calls (other services, third-party APIs, infrastructure)

### Operational notes

Anything about deployment, scaling, monitoring, on-call surface that doesn't belong in a runbook.

## Key Rules

- <hard constraint that MUST or MUST NOT be done when working on this service>
- <invariant the service is responsible for enforcing>

## See Also

- [[related-note]] — why it's related
