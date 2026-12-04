"""Minimal async Redash client (ported from ProgramOps): run a saved query fresh with
parameters, poll the job, return {"columns", "rows"}. One global REDASH_API_KEY.
Raises RedashError (message is user-safe)."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from core.config import settings

# Redash job statuses
_QUEUED, _STARTED, _SUCCESS, _FAILURE = 1, 2, 3, 4


class RedashError(Exception):
    pass


async def run_query(
    query_id: str | int,
    parameters: dict[str, Any] | None = None,
    poll_interval: float = 2,
    max_wait: float = 300,
    max_age: int = 0,
) -> dict[str, Any]:
    """Params use the query's parameter names, without the `p_` browser-URL prefix
    (e.g. `p_Admin_Email` in the URL -> {"Admin_Email": ...})."""
    if not settings.REDASH_API_KEY:
        raise RedashError("Redash isn't connected yet. Set REDASH_API_KEY.")
    try:
        async with aiohttp.ClientSession(
            base_url=settings.REDASH_BASE_URL.rstrip("/"),
            headers={"Authorization": f"Key {settings.REDASH_API_KEY}"},
            timeout=aiohttp.ClientTimeout(
                total=max_wait + 60, connect=15, sock_read=60
            ),
        ) as s:
            async with s.post(
                f"/api/queries/{query_id}/results",
                json={"parameters": parameters or {}, "max_age": max_age},
            ) as r:
                if r.status != 200:
                    raise RedashError(
                        f"Redash rejected query {query_id} ({r.status}): {(await r.text())[:200]}"
                    )
                data = await r.json()
            if "query_result" in data:
                result_id = data["query_result"]["id"]
            else:
                job_id, waited = data["job"]["id"], 0.0
                while True:
                    async with s.get(f"/api/jobs/{job_id}") as r:
                        job = (await r.json())["job"]
                    if job["status"] == _SUCCESS:
                        result_id = job["query_result_id"]
                        break
                    if job["status"] == _FAILURE:
                        raise RedashError(
                            f"Query {query_id} failed: {job.get('error', 'unknown error')}"
                        )
                    if waited >= max_wait:
                        raise RedashError(
                            f"Query {query_id} timed out after {max_wait:.0f}s."
                        )
                    await asyncio.sleep(poll_interval)
                    waited += poll_interval
            async with s.get(f"/api/queries/{query_id}/results/{result_id}.json") as r:
                r.raise_for_status()
                result = (await r.json())["query_result"]["data"]
            return {
                "columns": result.get("columns", []),
                "rows": result.get("rows", []),
            }
    except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError) as e:
        raise RedashError(
            f"Couldn't reach Redash (VPN?): {e.__class__.__name__}"
        ) from e
