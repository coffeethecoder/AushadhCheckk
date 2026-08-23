"""Admin API router (CLAUDE.md §3.2).

Every route here sits behind `require_admin`, enforced server-side. Hiding the
/admin route in React is a UX affordance, never authorization.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_admin
from app.db import get_db
from app.models.user import User
from app.schemas.admin import AdminStats
from app.services.admin_service import AdminService

router = APIRouter(prefix="/admin", tags=["admin"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
AdminUser = Annotated[User, Depends(require_admin)]


@router.get("/stats", response_model=AdminStats, summary="Operational counters")
async def stats(_admin: AdminUser, db: DbSession) -> AdminStats:
    """Registry size, scan volume and verdict split.

    Fields we cannot measure yet come back as null rather than a placeholder —
    `parse_accuracy` above all. Quoting an unmeasured accuracy figure on an
    admin dashboard is how it ends up in a slide.
    """
    return await AdminService(db).stats()
