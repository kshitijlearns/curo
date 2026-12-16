"""Remove everything CURO holds for one Instagram handle, so testing can start from the start.

Asked for by the owner of a test handle. For every CURO account that used the handle (saved
or guest), it runs the same deletion as DELETE /v1/me (sign-in, projects, recordings, uploads,
collected data), then removes the handle's own record too, instead of keeping it as opted out.

Runs once at startup for each handle in CURO_PURGE_HANDLES (comma separated), so it needs no
endpoint or secret. Remove the variable afterwards; running it again finds nothing.
Logs counts only, never an email.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

from curo.db import service_connection
from curo.services.deletion import delete_creator

log = logging.getLogger("curo.purge")


def _clean(username: str) -> str:
    return username.strip().lstrip("@").lower()


def purge_handle(username: str) -> dict[str, Any]:
    handle = _clean(username)
    if not handle:
        return {"handle": handle, "creators": 0}
    with service_connection() as conn:
        creators = conn.execute(
            """
            select c.id, (u.email is not null and u.email <> '') as has_email
              from public.creators c
              left join auth.users u on u.id = c.user_id
             where c.ig_username = %s
                or c.account_id in (select id from public.accounts where username = %s)
            """,
            (handle, handle),
        ).fetchall()
    for c in creators:
        delete_creator(c["id"])
    with service_connection() as conn:
        accounts = conn.execute(
            "delete from public.accounts where username = %s returning id", (handle,)
        ).fetchall()
    result = {
        "handle": handle,
        "creators": len(creators),
        "email_sign_ins": sum(1 for c in creators if c["has_email"]),
        "guest_sign_ins": sum(1 for c in creators if not c["has_email"]),
        "handle_records": len(accounts),
    }
    log.info("purged handle: %s", result)
    return result


def purge_from_env() -> None:
    raw = os.environ.get("CURO_PURGE_HANDLES", "")
    for handle in filter(None, (_clean(h) for h in raw.split(","))):
        try:
            purge_handle(handle)
        except Exception:  # never stop the app from starting
            log.exception("purging a handle failed")


def start_purge_from_env() -> None:
    """In the background, so the health check isn't held up."""
    if os.environ.get("CURO_PURGE_HANDLES", "").strip():
        threading.Thread(target=purge_from_env, name="curo-purge", daemon=True).start()
