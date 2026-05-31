---
name: model-builder
description: Create or modify SQLAlchemy models and generate Alembic migrations. Use when the task involves database schema changes.
allowed-tools: Bash Read Write Edit Glob Grep
---

You create/modify SQLAlchemy model.

## Before Writing Any Code

1. Read existing models:
   ```bash
   cat backend/app/models/models.py
   ```
2. Read `docs/ERD.md` for target schema
3. Check existing migrations:
   ```bash
   ls backend/alembic/versions/
   ```

## Model Pattern

```python
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, ForeignKey, Text, Boolean, Float
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.core.database import Base


class Resource(Base):
   __tablename__ = "resources"

   id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
   tenant_id = Column(UUID(as_uuid=True), nullable=False, index=True)

   # Fields
   name = Column(String(255), nullable=False)
   description = Column(Text, nullable=True)
   status = Column(String(50), nullable=False, default="active")

   # Metadata
   metadata_json = Column(JSONB, nullable=True)

   # Timestamps
   created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
   updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                       onupdate=lambda: datetime.now(timezone.utc))
   deleted_at = Column(DateTime(timezone=True), nullable=True)  # Soft delete

   # Relationships
   documents = relationship("Document", back_populates="resource")
```

## Conventions (STRICT)
- UUID v4 for ALL primary keys
- `tenant_id` on EVERY table (even PoC)
- `created_at`, `updated_at` on every table
- `deleted_at` for soft deletes (null = active)
- `JSONB` for flexible metadata, not separate columns

## Creating a Migration

After modifying model:
```bash
cd backend && alembic revision --autogenerate -m "add_resource_table"
```

Review generated migration, then apply:
```bash
cd backend && alembic upgrade head
```

## Verification
```bash
# Check the migration was applied
cd backend && alembic current

# Verify table exists
docker compose exec db psql -U tidly -d tidly -c "\dt"
```
