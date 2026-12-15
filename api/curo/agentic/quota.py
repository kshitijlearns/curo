"""Daily caps that keep the MVP inside free plans (Apify $5/month, Tavily 1,000 searches/month).

A cap of 0 turns the check off. When Redis is unreachable the check is skipped rather than
blocking the creator; the provider's own limit then still applies.
"""

from __future__ import annotations

from curo import clock
from curo.agentic.errors import WorkflowError
from curo.config import get_settings
from curo.redis_client import get_redis

LABELS = {
    "apify": "Instagram reads",
    "search": "web searches",
}


def take(name: str) -> None:
    """Count one use of a free service today, or refuse once today's cap is reached."""
    limit = getattr(get_settings(), f"agentic_{name}_daily")
    if limit <= 0:
        return
    key = f"agentic:quota:{name}:{clock.now():%Y%m%d}"
    try:
        r = get_redis()
        used = r.incr(key)
        r.expire(key, 2 * 86400)
    except Exception:  # a missing Redis must not block the creator
        return
    if used > limit:
        raise WorkflowError(
            429,
            "free_quota_used",
            f"CURO's free allowance of {LABELS[name]} for today is used up. Try again tomorrow.",
            limit=limit,
        )
