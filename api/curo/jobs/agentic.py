"""A1's data collection: the creator's public Instagram profile and recent reels, through
the public-data provider (Apify). Lighter than full onboarding: no comments, no video
understanding, so the agent network only needs Apify to start."""

from __future__ import annotations

from typing import Any

from curo import clock, providers
from curo.db import service_connection
from curo.jobs import JobContext, JobFailed, job
from curo.providers.public_data import AccountNotFound, PrivateAccount
from curo.services import collection as store

AGENTIC_REELS = 30


@job("agentic_collect_profile")
def agentic_collect_profile(ctx: JobContext) -> dict[str, Any]:
    username = ctx.payload["username"].lower().lstrip("@")
    provider = providers.get_public_data()
    now = clock.now()
    ctx.progress(step="profile", message=f"Reading @{username}")
    try:
        profile = provider.get_profile(username)
    except PrivateAccount as exc:
        raise JobFailed("CURO can only read public profiles.") from exc
    except AccountNotFound as exc:
        raise JobFailed("We couldn't find that account. Check the spelling?") from exc
    with service_connection() as conn:
        account_id = store.upsert_account(conn, profile, now)
        conn.execute(
            "update public.creators set account_id = %s, ig_username = %s where id = %s",
            (account_id, username, ctx.creator_id),
        )
    ctx.progress(step="reels", message="Reading your latest reels")
    reels = provider.get_reels(username, limit=AGENTIC_REELS)
    with service_connection() as conn:
        for r in reels:
            store.upsert_reel(conn, account_id, r, now, "onboarding")
    ctx.progress(step="ready", message="Your reels are in")
    return {"account_id": str(account_id), "reels": len(reels), "followers": profile.followers}
