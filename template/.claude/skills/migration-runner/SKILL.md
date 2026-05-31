---
name: migration-runner
description: Create and run Alembic database migrations safely. Use when schema changes need to be applied.
allowed-tools: Bash Read Glob Grep
---

Manage DB migrations with Alembic.

## Create a Migration

```bash
cd backend && alembic revision --autogenerate -m "descriptive_name_here"
```

## Review the Migration (ALWAYS)

Read generated file:

```bash
ls -t backend/alembic/versions/ | head -1
# Then read the file
```

Check:

- `upgrade()` has expected changes
- `downgrade()` properly reverses
- No data-loss ops (`DROP COLUMN`) without explicit approval

## Apply the Migration

```bash
cd backend && alembic upgrade head
```

## Verify

```bash
# Check current state
cd backend && alembic current

# Check history
cd backend && alembic history --verbose

# Verify in database
docker compose exec db psql -U tidly -d tidly -c "\dt"
```

## Rollback (if needed)

```bash
# Go back one revision
cd backend && alembic downgrade -1

# Go to specific revision
cd backend && alembic downgrade <revision_id>
```

## Rules

- ALWAYS review auto-generated migrations before applying
- NEVER delete or modify already-applied migration files
- Names descriptive: `add_search_index`, `create_alerts_table`
- Test on clean DB if possible
