"""Evidence store: every search result or reel a tool returns is saved with an id, and
agents may cite only those ids."""

from __future__ import annotations

from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from curo import clock


def add(conn: psycopg.Connection, project_id, items: list[dict]) -> list[dict]:
    out = []
    now = clock.now()
    for it in items:
        row = conn.execute(
            """insert into public.agentic_sources
                 (project_id, kind, provider, url, title, snippet, published_at, retrieved_at,
                  query, data)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
            (
                project_id,
                it["kind"],
                it["provider"],
                it.get("url"),
                (it.get("title") or "")[:300],
                (it.get("snippet") or "")[:1500],
                it.get("published_at"),
                now,
                (it.get("query") or "")[:300],
                Jsonb(it.get("data") or {}),
            ),
        ).fetchone()
        out.append({"source_id": str(row["id"]), **public(it, now)})
    return out


def public(it: dict, retrieved_at: datetime) -> dict:
    pub = it.get("published_at")
    return {
        "kind": it["kind"],
        "url": it.get("url"),
        "title": it.get("title"),
        "snippet": (it.get("snippet") or "")[:500],
        "published_at": pub.isoformat() if isinstance(pub, datetime) else pub,
        "retrieved_at": retrieved_at.isoformat(),
    }


def by_ids(conn: psycopg.Connection, project_id, ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    clean = []
    for i in ids:
        try:
            from uuid import UUID

            clean.append(str(UUID(str(i))))
        except ValueError:
            continue
    if not clean:
        return {}
    rows = conn.execute(
        "select * from public.agentic_sources where project_id = %s and id = any(%s::uuid[])",
        (project_id, clean),
    ).fetchall()
    return {str(r["id"]): r for r in rows}


def ids(conn: psycopg.Connection, project_id) -> set[str]:
    rows = conn.execute(
        "select id from public.agentic_sources where project_id = %s", (project_id,)
    ).fetchall()
    return {str(r["id"]) for r in rows}
