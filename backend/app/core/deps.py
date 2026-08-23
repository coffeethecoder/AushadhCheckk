"""Request dependencies: current user and role guards (CLAUDE.md §3.2).

Every protected endpoint enforces its role here, server-side. Hiding a button
or a route in React is a UX affordance, never authorization.
"""

import uuid
from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.db import get_db
from app.models.user import User, UserRole
from app.repositories.user_repo import UserRepository

ACCESS_COOKIE = "ac_access"
REFRESH_COOKIE = "ac_refresh"

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user_optional(request: Request, db: DbSession) -> User | None:
    """Resolve the signed-in user, or None for a guest.

    Used where a guest is a legitimate caller — the scan flow works without an
    account, and `/alerts/unread-count` answers 0 rather than 401.
    """
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        return None

    payload = decode_access_token(token)
    if payload is None:
        return None

    subject = payload.get("sub")
    if not subject:
        return None
    try:
        user_id = uuid.UUID(str(subject))
    except ValueError:
        return None

    return await UserRepository(db).get_by_id(user_id)


async def get_current_user(
    user: Annotated[User | None, Depends(get_current_user_optional)],
) -> User:
    """Require a signed-in user. 401 for a guest.

    401 is the correct answer for "no valid session" — the frontend treats it as
    the guest case rather than an error (api-contract.md).
    """
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_current_user_optional)]


def require_role(
    *allowed: UserRole,
) -> Callable[[User], Coroutine[Any, Any, User]]:
    """Build a dependency that admits only the listed roles.

    There is no implicit privilege inheritance (§3.2): an admin does not pass a
    pharmacist guard unless `ADMIN` is named explicitly. Being deliberate beats
    a hierarchy that quietly grants more than intended.
    """
    permitted = frozenset(allowed)

    async def _guard(user: CurrentUser) -> User:
        if user.role not in permitted:
            # 403, not 404: the caller is authenticated and the route itself is
            # not a secret. Resource *existence* is what a 404 protects, and
            # that is handled by owner-filtered queries.
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this resource.",
            )
        return user

    return _guard


# Ready-made guards for the routers still to be built.
require_admin = require_role(UserRole.ADMIN)
require_pharmacist = require_role(UserRole.PHARMACIST, UserRole.ADMIN)
