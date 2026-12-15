"""Role lookup shared by sign-in (core.users) and the API guards (dashboard.access)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.orm import AccessMember

SUPER_ADMIN, SUPPORT, INFOSEC = "super_admin", "support", "infosec"
ROLES = (SUPER_ADMIN, SUPPORT, INFOSEC)


async def role_of(session: AsyncSession, email: str | None) -> str | None:
    if not email:
        return None
    return (
        await session.execute(
            select(AccessMember.role).where(AccessMember.email == email.strip().lower())
        )
    ).scalar_one_or_none()
