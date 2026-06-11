---
slug: {{slug}}
title: {{title}}
status: draft
stage: concept
created: {{created}}
---

# {{title}} — PRD (concept stage)

> **Owner-facing product requirements doc.** NOT an engineering spec.
> Goal: get product owners to greenlight this direction. Once approved,
> this PRD is graduated into the feature stage via
> `stepan concept finish {{slug}}`.

## Problem
<1 paragraph — what tenants complain about today, in their words>

## Goal
<single sentence — the bet we're placing>

## Audience
- **Primary**: <who benefits most>
- **Secondary**: <other beneficiaries>

## Success metric (POC pilot)
<concrete, measurable thresholds with a time window. If we miss all of
them, we discard the bet.>

- <metric 1>
- <metric 2>
- <qualitative bar>

## User experience
<high level — entry points, screens, key interactions. Reference
screenshots from assets/screenshots/ once they exist.>

## Staging plan

Every PRD MUST address all four canonical stages. If a stage doesn't
apply, list it with "n/a — why".

### POC (proves the bet)
<smallest slice that proves this is worth pursuing — 1-2 pilot tenants,
behind a feature flag>

### MVP (works for everyone)
<first version that ships to all tenants — basic functionality, no
polish>

### MLP (users love it)
<polished, edge-cases covered, micro-interactions — Minimum Lovable
Product>

### Full
<long-tail polish, integrations, admin settings>

## Tech notes
<only what owners need to know — vendor lock-in, data privacy, third-
party dependencies. NOT implementation detail.>

## Non-goals
<explicit deferrals so owners can't expand scope mid-meeting>

## Open questions
<items needing owner input before engineering can start>
