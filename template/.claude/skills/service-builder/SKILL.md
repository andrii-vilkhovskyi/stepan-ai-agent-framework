---
name: service-builder
description: Create a service class implementing business logic. Use when the task involves core business logic that goes beyond simple CRUD.
allowed-tools: Bash Read Write Edit Glob Grep
---

Create service class for business logic.

## Before Writing Any Code

1. Read existing services, learn pattern:
   ```bash
   ls backend/app/services/
   ```
2. Read at least one existing service file completely
3. Read models it interacts with
4. Read `docs/FLOWS.md` for business flow

## Service Pattern

```python
"""
Service for <resource> business logic.

All database access goes through services, not routes.
Routes are thin wrappers that call services.
"""

import structlog
from uuid import UUID
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import Resource
from app.schemas.schemas import ResourceCreate, ResourceUpdate

logger = structlog.get_logger()


class ResourceService:
   """Handles all <resource> business logic."""

   def __init__(self, db: AsyncSession):
      self.db = db

   async def create(self, tenant_id: UUID, data: ResourceCreate) -> dict:
      """Create a new resource."""
      resource = Resource(
         tenant_id=tenant_id,
         **data.model_dump(),
      )
      self.db.add(resource)
      await self.db.commit()
      await self.db.refresh(resource)

      logger.info("resource.created", resource_id=str(resource.id), tenant_id=str(tenant_id))
      return self._to_dict(resource)

   async def get(self, tenant_id: UUID, resource_id: UUID) -> dict | None:
      """Get a resource by ID (tenant-scoped)."""
      stmt = (
         select(Resource)
         .where(Resource.id == resource_id)
         .where(Resource.tenant_id == tenant_id)
         .where(Resource.deleted_at.is_(None))  # Soft delete filter
      )
      result = await self.db.execute(stmt)
      resource = result.scalar_one_or_none()
      return self._to_dict(resource) if resource else None

   async def list(
           self,
           tenant_id: UUID,
           page: int = 1,
           per_page: int = 20,
   ) -> tuple[list[dict], int]:
      """List resources with pagination (tenant-scoped)."""
      base_query = (
         select(Resource)
         .where(Resource.tenant_id == tenant_id)
         .where(Resource.deleted_at.is_(None))
      )

      # Count
      count_stmt = select(func.count()).select_from(base_query.subquery())
      total = (await self.db.execute(count_stmt)).scalar() or 0

      # Paginate
      stmt = base_query.offset((page - 1) * per_page).limit(per_page)
      result = await self.db.execute(stmt)
      items = [self._to_dict(r) for r in result.scalars().all()]

      return items, total

   async def delete(self, tenant_id: UUID, resource_id: UUID) -> bool:
      """Soft delete a resource."""
      from datetime import datetime, timezone
      stmt = (
         select(Resource)
         .where(Resource.id == resource_id)
         .where(Resource.tenant_id == tenant_id)
         .where(Resource.deleted_at.is_(None))
      )
      result = await self.db.execute(stmt)
      resource = result.scalar_one_or_none()
      if not resource:
         return False

      resource.deleted_at = datetime.now(timezone.utc)
      await self.db.commit()
      logger.info("resource.deleted", resource_id=str(resource_id))
      return True

   @staticmethod
   def _to_dict(resource: Resource) -> dict:
      """Convert model to dict for API response."""
      return {
         "id": str(resource.id),
         "name": resource.name,
         "status": resource.status,
         "created_at": resource.created_at.isoformat() if resource.created_at else None,
         "updated_at": resource.updated_at.isoformat() if resource.updated_at else None,
      }
```

## Key Rules
- ALL queries must include `tenant_id` filter
- ALL queries must exclude soft-deleted records (`.where(deleted_at.is_(None))`)
- Use `structlog` for all logging
- Return dicts from services, not ORM objects (serialization boundary)
- Services never raise HTTP exceptions — routes do that
