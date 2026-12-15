"""A1's evidence: what CURO has collected from the creator's public Instagram (through Apify,
the app's public-data provider) and the numbers measured from it.

Collection itself is CURO's existing onboarding pipeline (POST /v1/onboarding/username);
this module only reads what was stored, so an agent turn never waits on a scrape.
"""

from __future__ import annotations

import statistics
from collections import Counter

import psycopg

from curo.agentic.errors import WorkflowError


def creator_row(conn: psycopg.Connection) -> dict:
    row = conn.execute(
        """select c.*, a.username, a.full_name, a.bio, a.followers, a.following, a.posts,
                  a.category, a.is_private, a.status as account_status, a.last_collected_at
             from public.creators c left join public.accounts a on a.id = c.account_id
            where c.user_id = auth.uid()"""
    ).fetchone()
    if row is None:
        raise WorkflowError(
            409, "no_creator", "Add your Instagram username first (onboarding), then try again"
        )
    return row


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 1) if values else None


def profile_data(conn: psycopg.Connection, max_reels: int = 30) -> dict:
    """The creator's collected profile and recent reels, with measured stats and limits."""
    c = creator_row(conn)
    limitations: list[str] = []
    if c["account_id"] is None or c["last_collected_at"] is None:
        raise WorkflowError(
            409,
            "not_collected",
            "Instagram data hasn't been collected yet; finish onboarding and wait for it",
        )
    if c["is_private"]:
        limitations.append("The account is private, so no reels could be read.")
    reels = conn.execute(
        """select r.shortcode, r.permalink, r.posted_at, r.duration_s, r.caption, r.hashtags,
                  r.audio_name, r.is_paid_partnership, r.likes_hidden, r.comments_disabled,
                  m.views, m.likes, m.comments, m.shares, m.taken_at, m.age_hours
             from public.reels r
             left join lateral (
                   select * from public.metric_snapshots s
                    where s.reel_id = r.id order by s.taken_at desc limit 1) m on true
            where r.account_id = %s and not r.is_deleted
            order by r.posted_at desc limit %s""",
        (c["account_id"], max_reels),
    ).fetchall()
    if not reels:
        limitations.append("No reels were collected for this account.")
    views = [float(r["views"]) for r in reels if r["views"] is not None]
    likes = [float(r["likes"]) for r in reels if r["likes"] is not None]
    comments = [float(r["comments"]) for r in reels if r["comments"] is not None]
    if reels and len(views) < len(reels):
        limitations.append(f"Views are unknown for {len(reels) - len(views)} reels.")
    hidden = sum(1 for r in reels if r["likes_hidden"])
    if hidden:
        limitations.append(f"Likes are hidden on {hidden} reels.")
    cadence = None
    if len(reels) >= 2:
        span_days = (reels[0]["posted_at"] - reels[-1]["posted_at"]).total_seconds() / 86400
        cadence = round(len(reels) / max(span_days / 7, 1 / 7), 1)
    tags = Counter(t.lower() for r in reels for t in r["hashtags"] or [])
    measured = {
        "reels_analysed": len(reels),
        "followers": c["followers"],
        "median_views": _median(views),
        "median_likes": _median(likes),
        "median_comments": _median(comments),
        "reels_per_week": cadence,
        "median_duration_s": _median([float(r["duration_s"]) for r in reels if r["duration_s"]]),
        "top_hashtags": [t for t, _ in tags.most_common(10)],
        "collected_at": c["last_collected_at"].isoformat(),
        "source": "Instagram public data, collected by CURO",
    }
    top = sorted((r for r in reels if r["views"] is not None), key=lambda r: -r["views"])[:5]
    return {
        "handle": c["username"] or c["ig_username"],
        "full_name": c["full_name"],
        "bio": c["bio"],
        "category": c["category"],
        "stated": {
            "niche": c["niche"],
            "goal": c["goal"],
            "formats": c["formats"],
            "languages": c["languages"],
        },
        "measured": measured,
        "top_reels": [r["shortcode"] for r in top],
        "reels": [
            {
                "shortcode": r["shortcode"],
                "url": r["permalink"],
                "posted_at": r["posted_at"].isoformat(),
                "duration_s": float(r["duration_s"]) if r["duration_s"] is not None else None,
                "caption": (r["caption"] or "")[:300],
                "hashtags": (r["hashtags"] or [])[:10],
                "views": r["views"],
                "likes": r["likes"],
                "comments": r["comments"],
                "metrics_age_hours": float(r["age_hours"]) if r["age_hours"] is not None else None,
            }
            for r in reels
        ],
        "limitations": limitations,
    }


def reel_shortcodes(conn: psycopg.Connection) -> set[str]:
    c = creator_row(conn)
    if c["account_id"] is None:
        return set()
    rows = conn.execute(
        "select shortcode from public.reels where account_id = %s", (c["account_id"],)
    ).fetchall()
    return {r["shortcode"] for r in rows}
