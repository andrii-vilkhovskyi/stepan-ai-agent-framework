---
title: "Map of Content"
aliases:
  - "MOC"
  - "Index"
tags:
  - area/architecture
  - type/overview
  - status/active
created: {{created}}
updated: {{created}}
---

# Map of Content

> The top-level entry point for every agent. Walk down from here to find what you need.

## How to read this map

This is the canonical index for the entire vault. Every top-level area
of knowledge has an entry below. When new areas are added, the
docs-librarian updates this file.

If a search would normally start with "find me notes about X", start
here instead — the structure is faster than full-text search and uses
fewer tokens.

## Top-level areas

### [[architecture]]

Cross-project technical knowledge: shared services, integrations,
infrastructure. Read this when the question is "how does this part
of the system work" and the answer is not specific to one project.

### [[domain]]

Cross-project business knowledge: concepts, workflows, decisions
that apply across the product. Read this when the question is
"what does this business term mean" or "how does this process work".

### [[guides]]

Cross-project how-to knowledge: dev setup, deployment procedures,
common troubleshooting. Read this when the question is "how do I
do X".

### [[runbooks]]

Incident response procedures. Read this when an alert fires and you
need a checklist.

### [[references]]

Lookup tables, config maps, API contracts. Read this when you need
a value, not an explanation.

### [[projects]]

Per-project knowledge. Inside each project folder you'll find the
overview, decisions, and either `bundles/` (for monoliths) or
`domains/` (for microservices), each with its own structure.

## See Also

- [[tags]] — the canonical tag taxonomy
- [[glossary]] — domain terms and definitions
