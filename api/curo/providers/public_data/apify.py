"""Apify implementation of PublicDataProvider (logged-out public data only).

Uses Apify's own Instagram actors through the REST API's run-sync-get-dataset-items call:

* profile  — apify/instagram-profile-scraper   input {"usernames": [...]}
* reels    — apify/instagram-reel-scraper      input {"username": [...], "resultsLimit": n}
* comments — apify/instagram-comment-scraper   input {"directUrls": [...], "resultsLimit": n}
* hashtag  — apify/instagram-hashtag-scraper   input {"hashtags": [...], "resultsType": "reels"}

Override any of them with APIFY_*_ACTOR_ID. Field names follow the actors' published input
schemas and sample output (checked 14 Dec 2026); record real responses with
tools/record_contracts.py and add them to tests/contracts once APIFY_TOKEN is set.
A count the actor doesn't show (Apify reports hidden likes as -1) is None, never 0.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import httpx

from .base import (
    AccountNotFound,
    CommentData,
    HashtagPageData,
    MediaUnavailable,
    PrivateAccount,
    ProfileData,
    PublicDataProvider,
    ReelData,
    TransientError,
)

API = "https://api.apify.com/v2"
DEFAULT_ACTORS = {
    "profile": "apify~instagram-profile-scraper",
    "reels": "apify~instagram-reel-scraper",
    "comments": "apify~instagram-comment-scraper",
    "hashtag": "apify~instagram-hashtag-scraper",
}
RUN_TIMEOUT_S = 120
MAX_DOWNLOAD = 100 * 1024 * 1024


class ApifyProvider(PublicDataProvider):
    name = "apify"

    def __init__(self, token: str, actors: dict[str, str], client: httpx.Client | None = None):
        self.token = token
        self.actors = {k: (actors.get(k) or v).replace("/", "~") for k, v in DEFAULT_ACTORS.items()}
        self.client = client or httpx.Client(timeout=RUN_TIMEOUT_S + 30)

    def _run(self, which: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.token:
            raise CollectionFailedHere("APIFY_TOKEN is not set")
        url = f"{API}/acts/{self.actors[which]}/run-sync-get-dataset-items"
        try:
            res = self.client.post(
                url,
                params={"timeout": RUN_TIMEOUT_S, "format": "json", "clean": "true"},
                headers={"Authorization": f"Bearer {self.token}"},
                json=payload,
            )
        except httpx.HTTPError as exc:
            raise TransientError(f"apify {which}: {exc}") from exc
        if res.status_code in (408, 429) or res.status_code >= 500:
            raise TransientError(f"apify {which}: HTTP {res.status_code}")
        if res.status_code >= 400:
            raise CollectionFailedHere(f"apify {which}: HTTP {res.status_code} {res.text[:200]}")
        data = res.json()
        if not isinstance(data, list):
            raise TransientError(f"apify {which}: unexpected response")
        return data

    def get_profile(self, username):
        items = self._run("profile", {"usernames": [username]})
        return parse_profile(items)

    def get_reels(self, username, limit=50):
        items = self._run("reels", {"username": [username], "resultsLimit": limit})
        _raise_for_errors(items)
        return parse_reels(items)[:limit]

    def get_reels_by_shortcodes(self, username, shortcodes):
        if not shortcodes:
            return []
        urls = [f"https://www.instagram.com/reel/{sc}/" for sc in shortcodes]
        items = self._run("reels", {"username": urls})  # one run for every reel
        wanted = set(shortcodes)
        return [r for r in parse_reels(items) if r.shortcode in wanted]

    def get_comments(self, permalink, limit=100, since=None):
        items = self._run("comments", {"directUrls": [permalink], "resultsLimit": limit})
        out = parse_comments(items)
        if since is not None:
            out = [c for c in out if c.posted_at is None or c.posted_at > since]
        return out[:limit]

    def get_hashtag_page(self, tag, limit=50):
        tag = tag.lstrip("#")
        items = self._run(
            "hashtag", {"hashtags": [tag], "resultsType": "reels", "resultsLimit": limit}
        )
        return parse_hashtag_page(tag, items)

    def download(self, url):
        try:
            with self.client.stream("GET", url, timeout=60) as res:
                if res.status_code in (403, 404, 410):
                    raise MediaUnavailable(url)
                if res.status_code >= 400:
                    raise TransientError(f"download: HTTP {res.status_code}")
                chunks, size = [], 0
                for chunk in res.iter_bytes():
                    size += len(chunk)
                    if size > MAX_DOWNLOAD:
                        raise MediaUnavailable("media is larger than 100 MB")
                    chunks.append(chunk)
                return b"".join(chunks)
        except httpx.HTTPError as exc:
            raise TransientError(f"download: {exc}") from exc


class CollectionFailedHere(TransientError):
    """A 4xx from Apify (bad token, actor not rented, bad input): retrying won't help, but
    the failover still tries the backup provider."""


# ---------------------------------------------------------------- reading Apify's items
# Pure functions from the vendor's raw items to CURO's models: the provider calls them, and
# tests/test_contracts.py replays recorded responses through them.


def _count(value: Any) -> int | None:
    """Apify shows a hidden count as -1 (or leaves it out): that's unknown, not zero."""
    if value is None or isinstance(value, bool):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def _when(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, UTC)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _errors(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        i for i in items if isinstance(i, dict) and (i.get("error") or i.get("errorDescription"))
    ]


def _raise_for_errors(items: list[dict[str, Any]]) -> None:
    errs = _errors(items)
    if errs and len(errs) == len(items):
        text = " ".join(str(e.get("errorDescription") or e.get("error")) for e in errs).lower()
        if "private" in text:
            raise PrivateAccount(text[:200])
        if (
            "not found" in text
            or "not_found" in text
            or "doesn't exist" in text
            or "no_items" in text
        ):
            raise AccountNotFound(text[:200])


def parse_profile(items: list[dict[str, Any]]) -> ProfileData:
    _raise_for_errors(items)
    good = [i for i in items if isinstance(i, dict) and i.get("username") and not i.get("error")]
    if not good:
        raise AccountNotFound("no profile returned")
    p = good[0]
    if p.get("private"):
        raise PrivateAccount(p["username"])
    return ProfileData(
        username=str(p["username"]).lower(),
        full_name=p.get("fullName") or None,
        bio=p.get("biography") or None,
        followers=_count(p.get("followersCount")),
        following=_count(p.get("followsCount")),
        posts=_count(p.get("postsCount")),
        category=p.get("businessCategoryName") or None,
        is_private=bool(p.get("private")),
    )


def _audio(music: Any) -> str | None:
    if not isinstance(music, dict):
        return None
    song = music.get("song_name") or music.get("songName")
    artist = music.get("artist_name") or music.get("artistName")
    if song and artist:
        return f"{song} · {artist}"[:200]
    return (song or artist or None) and str(song or artist)[:200]


def _is_video(item: dict[str, Any]) -> bool:
    return (
        item.get("type") == "Video"
        or item.get("productType") == "clips"
        or item.get("videoDuration") is not None
        or bool(item.get("videoUrl"))
    )


def parse_reel(item: dict[str, Any]) -> ReelData:
    sc = item.get("shortCode") or item.get("shortcode")
    media_id = item.get("id")
    posted = _when(item.get("timestamp"))
    if not sc or not media_id or posted is None:
        raise ValueError("a reel item needs id, shortCode and timestamp")
    likes_raw = item.get("likesCount")
    likes = _count(likes_raw)
    comments_off = bool(item.get("isCommentsDisabled"))
    views = _count(item.get("videoPlayCount"))
    if views is None:
        views = _count(item.get("videoViewCount"))
    return ReelData(
        ig_media_id=str(media_id),
        shortcode=str(sc),
        permalink=item.get("url") or f"https://www.instagram.com/reel/{sc}/",
        owner_username=(item.get("ownerUsername") or None),
        posted_at=posted,
        duration_s=float(item["videoDuration"]) if item.get("videoDuration") is not None else None,
        caption=item.get("caption") or "",
        hashtags=[str(h).lstrip("#") for h in item.get("hashtags") or []],
        mentions=[str(m).lstrip("@") for m in item.get("mentions") or []],
        audio_name=_audio(item.get("musicInfo")),
        is_paid_partnership=bool(item.get("paidPartnership") or item.get("sponsors")),
        video_url=item.get("videoUrl") or None,
        thumb_url=item.get("displayUrl") or None,
        views=views,
        likes=likes,
        comments=None if comments_off else _count(item.get("commentsCount")),
        shares=_count(item.get("sharesCount")),
        likes_hidden=likes is None and likes_raw is not None,
        comments_disabled=comments_off,
    )


def parse_reels(items: list[dict[str, Any]]) -> list[ReelData]:
    out, seen = [], set()
    for item in items:
        if not isinstance(item, dict) or item.get("error") or not _is_video(item):
            continue
        reel = parse_reel(item)
        if reel.shortcode not in seen:
            seen.add(reel.shortcode)
            out.append(reel)
    return sorted(out, key=lambda r: r.posted_at, reverse=True)


_MENTION = re.compile(r"@[\w.]+")


def parse_comments(items: list[dict[str, Any]]) -> list[CommentData]:
    out = []
    for item in items:
        if not isinstance(item, dict) or item.get("error") or not item.get("id"):
            continue
        out.append(
            CommentData(
                ig_comment_id=str(item["id"]),
                text=str(item.get("text") or ""),
                author_handle=item.get("ownerUsername") or None,
                posted_at=_when(item.get("timestamp")),
                like_count=_count(item.get("likesCount")) or 0,
                reply_count=_count(item.get("repliesCount")) or 0,
            )
        )
    return out


def parse_hashtag_page(tag: str, items: list[dict[str, Any]]) -> HashtagPageData:
    reels = parse_reels(items)
    top = sorted((r for r in reels if r.views is not None), key=lambda r: -(r.views or 0))[:10]
    return HashtagPageData(tag=tag.lstrip("#"), post_count=None, top=top, recent=reels)
