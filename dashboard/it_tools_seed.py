"""One-time import of the Access Control Matrix workbook into it_tools / tool_admins.

    python -m dashboard.it_tools_seed "/path/to/Acess Control Matrix-IT.xlsx"

Insert-only: a tool already in the DB (same name + department) is skipped, so re-running never overwrites edits
made in the tab (only a missing users-list link or remark is filled in)."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime
from typing import Any

import openpyxl
from sqlalchemy import select

from core.database import db_manager
from core.orm import ItTool, ToolAdmin

# Sheet spellings -> the canonical name used in "Tools List".
_CANON = {
    "gsuite": "google workspace",
    "google suite": "google workspace",
    "office365/microsoft": "office 365",
    "trellix and dlp": "trellix av & dlp",
    "adobe": "adobe sign",
    "essl timetrack device": "eSSL eTime Tracklite".lower(),
}
# Product names advisories use for these tools.
_ALIASES = {
    "office 365": [
        "microsoft office",
        "microsoft 365",
        "office 365",
        "microsoft word",
        "microsoft excel",
        "microsoft outlook",
        "microsoft powerpoint",
    ],
    "google workspace": [
        "google workspace",
        "gsuite",
        "g suite",
        "gmail",
        "google drive",
    ],
    "trellix av & dlp": ["trellix"],
    "sophos firewall": ["sophos firewall", "sophos xg", "sophos xgs", "sophos sfos"],
    "jumpcloud": ["jumpcloud"],
    "adobe sign": ["adobe acrobat", "acrobat reader", "acrobat dc", "adobe sign"],
    "zoom": ["zoom workplace", "zoom meetings", "zoom client", "zoom rooms"],
    "slack": ["slack desktop", "slack technologies", "slack workspace"],
    "essl etime tracklite": ["essl etime", "etime tracklite"],
    "hubspot": ["hubspot"],
}
_ROLE_FIXES = {
    "adminstartor": "Administrator",
    "administartor": "Administrator",
    "global adminstarator": "Global Administrator",
    "administartor with billing": "Administrator with billing",
}


def _s(v: Any) -> str | None:
    v = str(v).strip() if v is not None else ""
    return v or None


def _key(name: str | None) -> str:
    n = (name or "").strip().lower()
    return _CANON.get(n, n)


def _rows(ws):
    it = ws.iter_rows(values_only=True)
    next(it)
    return [r for r in it if any(c is not None for c in r)]


def load(path: str) -> list[dict[str, Any]]:
    wb = openpyxl.load_workbook(path, data_only=True)
    tools: dict[tuple[str, str | None], dict[str, Any]] = {}

    def get(name: str, dept: str | None = None) -> dict[str, Any]:
        k = (_key(name), dept)
        if k not in tools:
            tools[k] = {
                "name": name.strip(),
                "department": dept,
                "admins": [],
                "aliases": _ALIASES.get(_key(name), []),
                "watch_advisories": dept == "IT",
            }
        return tools[k]

    for r in _rows(wb["Tools List"]):
        t = get(r[0], _s(r[3]))
        t.update(
            licensing=_s(r[1]),
            description=_s(r[2]),
            owner=_s(r[4]),
            default_access=_s(r[5]),
            access_type=_s(r[6]),
            approver=_s(r[7]),
        )
    for r in _rows(wb["Digital Tools"]):
        t = get(r[1], _s(r[4]))
        if _s(r[2]) or _s(r[3]):
            t["admins"].append(
                {"name": _s(r[2]) or _s(r[3]), "email": _s(r[3]), "role": _s(r[5])}
            )
    # The IT sheet / license sheet name tools without a department: they belong to the IT-department row.
    for row in list(wb["IT"].iter_rows(min_row=2)):
        r = [c.value for c in row]
        if not any(r):
            continue
        t = get(_key(r[3]) if _key(r[3]) in {_key(k[0]) for k in tools} else r[3], "IT")
        t["admins"].append(
            {
                "name": _s(r[1]),
                "email": _s(r[2]),
                "role": _ROLE_FIXES.get((_s(r[4]) or "").lower(), _s(r[4])),
            }
        )
        t.setdefault("license_term", _s(r[5]))
        if row[6].hyperlink and row[6].hyperlink.target:
            t["users_list_url"] = row[6].hyperlink.target
    for r in _rows(
        next(ws for ws in wb if ws.title.strip() == "IT Tools license renewal capac")
    ):
        t = next(
            (v for k, v in tools.items() if k[0] == _key(r[1]) and k[1] == "IT"), None
        ) or get(r[1], "IT")
        exp = r[5]
        t.update(
            remarks=_s(r[9]),
            plan=_s(r[2]),
            vendor=_s(r[3]),
            license_term=_s(r[4]).lower() if _s(r[4]) else t.get("license_term"),
            license_expiry=exp.date() if isinstance(exp, datetime) else None,
            licenses_total=int(r[6]) if r[6] is not None else None,
            licenses_used=int(r[7]) if r[7] is not None else None,
        )
    return list(tools.values())


async def seed(path: str) -> tuple[int, int]:
    added = skipped = 0
    await db_manager.initialize()
    async with db_manager.session_factory()() as session:
        existing = {
            (_key(t.name), t.department): t
            for t in (await session.execute(select(ItTool))).scalars()
        }
        for d in load(path):
            if row := existing.get((_key(d["name"]), d["department"])):
                # Never overwrite edits; only fill fields the tab has no value for yet.
                for f in ("users_list_url", "remarks"):
                    if getattr(row, f) is None and d.get(f):
                        setattr(row, f, d[f])
                skipped += 1
                continue
            admins = d.pop("admins")
            seen, uniq = set(), []
            for a in admins:  # the IT and Digital sheets can repeat a person
                if (a["name"], a["role"]) not in seen and a["name"]:
                    seen.add((a["name"], a["role"]))
                    uniq.append(ToolAdmin(**a))
            session.add(
                ItTool(**d, admins=uniq, updated_by="seed:access-control-matrix")
            )
            added += 1
        await session.commit()
    await db_manager.close()
    return added, skipped


if __name__ == "__main__":
    print("added %d, skipped %d" % asyncio.run(seed(sys.argv[1])))
