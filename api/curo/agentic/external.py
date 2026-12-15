"""Outside services the agent tools use: web search (Tavily), scene images and speech to
text (Gemini). Each is optional: without its key the tool says plainly that it isn't set
up, and nothing is made up in its place. Tests swap these functions for labelled fakes.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from curo.agentic.errors import WorkflowError
from curo.config import get_settings

GEMINI = "https://generativelanguage.googleapis.com/v1beta/models"
TAVILY = "https://api.tavily.com/search"


def not_configured(what: str, key: str) -> WorkflowError:
    return WorkflowError(
        503, "not_configured", f"{what} isn't set up on this server ({key} is missing)"
    )


def _published(value: Any) -> datetime | None:
    if not value:
        return None
    for fmt in (None, "%a, %d %b %Y %H:%M:%S %Z"):
        try:
            if fmt is None:
                d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            else:
                d = datetime.strptime(str(value), fmt)
            return d if d.tzinfo else d.replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def tavily_search(query: str, max_results: int = 6, recent_days: int | None = None) -> list[dict]:
    key = get_settings().tavily_api_key
    if not key:
        raise not_configured("Web search", "TAVILY_API_KEY")
    body: dict[str, Any] = {
        "query": query[:400],
        "max_results": max(1, min(max_results, 10)),
        "search_depth": "basic",
        "include_answer": False,
        "topic": "news" if recent_days else "general",
    }
    if recent_days:
        body["days"] = max(1, min(recent_days, 365))
    try:
        res = httpx.post(TAVILY, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=25)
    except httpx.HTTPError as exc:
        raise WorkflowError(502, "search_failed", f"Web search didn't answer: {exc}") from exc
    if res.status_code in (429, 432, 433):
        raise WorkflowError(
            429, "free_quota_used", "The free web-search allowance is used up for this month"
        )
    if res.status_code >= 400:
        raise WorkflowError(502, "search_failed", f"Web search failed (HTTP {res.status_code})")
    return [
        {
            "kind": "web",
            "provider": "tavily",
            "url": r.get("url"),
            "title": r.get("title"),
            "snippet": r.get("content"),
            "published_at": _published(r.get("published_date")),
            "query": query,
        }
        for r in res.json().get("results", [])
        if r.get("url")
    ]


def _gemini(model: str, parts: list[dict], config: dict | None = None, timeout: float = 60) -> dict:
    key = get_settings().gemini_api_key
    if not key:
        raise not_configured("Gemini", "GEMINI_API_KEY")
    body: dict[str, Any] = {"contents": [{"role": "user", "parts": parts}]}
    if config:
        body["generationConfig"] = config
    try:
        res = httpx.post(
            f"{GEMINI}/{model}:generateContent",
            json=body,
            headers={"x-goog-api-key": key},
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        raise WorkflowError(502, "gemini_failed", f"Gemini didn't answer: {exc}") from exc
    if res.status_code >= 400:
        raise WorkflowError(502, "gemini_failed", f"Gemini failed (HTTP {res.status_code})")
    return res.json()


def _parts(resp: dict) -> list[dict]:
    cands = resp.get("candidates") or []
    return ((cands[0].get("content") or {}).get("parts") or []) if cands else []


def gemini_image(prompt: str) -> tuple[bytes, str]:
    """One storyboard frame. Returns (image bytes, mime type)."""
    s = get_settings()
    resp = _gemini(
        s.agentic_image_model, [{"text": prompt[:2000]}], {"responseModalities": ["IMAGE"]}
    )
    for part in _parts(resp):
        data = part.get("inlineData") or part.get("inline_data")
        if data and data.get("data"):
            return base64.b64decode(data["data"]), data.get("mimeType") or data.get(
                "mime_type"
            ) or "image/png"
    raise WorkflowError(502, "no_image", "The image model returned no image")


def gemini_transcribe(wav: bytes) -> str:
    s = get_settings()
    model = s.agentic_stt_model or s.gemini_video_model
    resp = _gemini(
        model,
        [
            {
                "text": "Transcribe this speech verbatim, in the language spoken. "
                "Return only the words, no timestamps or notes."
            },
            {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav).decode()}},
        ],
        timeout=90,
    )
    return " ".join(p.get("text", "") for p in _parts(resp)).strip()


# Swappable in tests (each fake is labelled as one in the test that sets it).
search: Callable[..., list[dict]] = tavily_search
image: Callable[[str], tuple[bytes, str]] = gemini_image
transcribe: Callable[[bytes], str] = gemini_transcribe


def reset() -> None:
    global search, image, transcribe
    search, image, transcribe = tavily_search, gemini_image, gemini_transcribe
