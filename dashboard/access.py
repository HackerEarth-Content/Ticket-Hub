"""Access management: who is a super admin, support or infosec member, plus the API guards that enforce it."""

from __future__ import annotations

import re

from fastapi import Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.access import INFOSEC, ROLES, SUPER_ADMIN, SUPPORT, role_of
from core.database import get_session
from core.orm import AccessMember, User
from core.users import current_active_user
from dashboard import audit

_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _require(*roles: str):
    async def guard(
        user=Depends(current_active_user), session: AsyncSession = Depends(get_session)
    ):
        if await role_of(session, user.email) not in roles:
            raise HTTPException(403, "Your role doesn't have access to this.")
        return user

    return guard


require_super = _require(SUPER_ADMIN)
require_support = _require(SUPER_ADMIN, SUPPORT)  # support dashboards
require_infosec = _require(SUPER_ADMIN, INFOSEC)  # security advisories, IT tools


def clean_email(raw: str) -> str:
    email = raw.strip().lower()
    if not _EMAIL.match(email):
        raise HTTPException(422, "Enter a valid email address.")
    return email


async def list_members(session: AsyncSession) -> list[dict]:
    rows = await session.execute(
        select(AccessMember, User.name)
        .outerjoin(User, func.lower(User.email) == AccessMember.email)
        .order_by(AccessMember.added_at, AccessMember.email)
    )
    return [
        {
            "email": m.email,
            "role": m.role,
            "name": name,
            "added_by": m.added_by,
            "added_at": m.added_at.isoformat(),
        }
        for m, name in rows
    ]


async def add_member(session: AsyncSession, email: str, role: str, by: str) -> None:
    email = clean_email(email)
    if await role_of(session, email):
        raise HTTPException(
            409, f"{email} already has access. Change their role instead."
        )
    session.add(AccessMember(email=email, role=role, added_by=by))
    audit.record(
        session,
        actor=by,
        scope=f"access:{email}",
        entity="access",
        name=email,
        action="create",
        changes={"role": [None, role]},
    )
    await session.commit()


async def set_role(session: AsyncSession, email: str, role: str, by: str) -> None:
    email = clean_email(email)
    member = await session.get(AccessMember, email)
    if member is None:
        raise HTTPException(404, "Member not found.")
    if email == by.lower():
        raise HTTPException(
            409, "You can't change your own role. Ask another super admin."
        )
    if member.role == role:
        return
    audit.record(
        session,
        actor=by,
        scope=f"access:{email}",
        entity="access",
        name=email,
        action="update",
        changes={"role": [member.role, role]},
    )
    member.role = role
    await session.commit()


async def remove_member(session: AsyncSession, email: str, by: str) -> None:
    email = clean_email(email)
    member = await session.get(AccessMember, email)
    if member is None:
        raise HTTPException(404, "Member not found.")
    if email == by.lower():
        raise HTTPException(409, "You can't remove yourself. Ask another super admin.")
    audit.record(
        session,
        actor=by,
        scope=f"access:{email}",
        entity="access",
        name=email,
        action="delete",
        changes={"role": [member.role, None]},
    )
    await session.execute(delete(AccessMember).where(AccessMember.email == email))
    await session.commit()


__all__ = ["ROLES", "require_infosec", "require_super", "require_support"]
