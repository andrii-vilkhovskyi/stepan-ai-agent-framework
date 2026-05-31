---
name: api-builder
description: Create a new FastAPI endpoint following the project's established patterns. Use when the task involves creating or modifying REST API routes.
allowed-tools: Bash Read Write Edit Glob Grep
---

Build FastAPI endpoint.

## Before Writing Any Code

1. Read existing routes, learn pattern:
   ```bash
   ls backend/app/api/v1/
   ```
2. Read one route file completely
3. Read Pydantic schemas in `backend/app/schemas/`
4. Read `docs/ERD.md` for data model

## File Structure

- Route handler: `backend/app/api/v1/<resource>.py`
- Pydantic schemas: `backend/app/schemas/<resource>.py` (or `schemas.py`)
- Service logic: `backend/app/services/<resource>_service.py`
- Tests: `backend/tests/test_<resource>.py`

## Route Pattern

```python
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from uuid import UUID

from app.core.database import get_db
from app.core.config import settings
from app.schemas.schemas import ResourceCreate, ResourceResponse
from app.services.resource_service import ResourceService

router = APIRouter(prefix="/resources", tags=["resources"])


@router.post("/", response_model=dict)
async def create_resource(
        data: ResourceCreate,
        db: AsyncSession = Depends(get_db),
):
   """Create a new resource."""
   service = ResourceService(db)
   result = await service.create(
      tenant_id=settings.default_tenant_id,  # PoC: single tenant
      data=data,
   )
   return {"data": result, "error": None}


@router.get("/", response_model=dict)
async def list_resources(
        page: int = Query(1, ge=1),
        per_page: int = Query(20, ge=1, le=100),
        db: AsyncSession = Depends(get_db),
):
   """List resources with pagination."""
   service = ResourceService(db)
   items, total = await service.list(
      tenant_id=settings.default_tenant_id,
      page=page,
      per_page=per_page,
   )
   return {
      "data": {"items": items, "total": total, "page": page, "per_page": per_page},
      "error": None,
   }
```

## Response Format (MANDATORY)
```json
// Success
{"data": {...}, "error": null}

// Error
{"data": null, "error": {"message": "...", "code": "NOT_FOUND"}}
```

## After Creating the Endpoint

1. Register router in `app/main.py`:
   ```python
   from app.api.v1.resource import router as resource_router
   app.include_router(resource_router, prefix="/api/v1")
   ```

2. Write tests
3. Run tests: `cd backend && pytest tests/ -v`
4. Test manually: `curl http://localhost:8000/api/v1/resources/`
