"""The site-paid model router (/v1/llm): the agent network's default inference.

The browser runtime posts OpenAI-style chat completions here with no key; the server adds
its own key and streams the answer back unchanged. By default the upstream is Gemini's free
tier (Google's OpenAI-compatible endpoint), so the demo costs nothing; Google may use
free-tier prompts to improve its products, which the page tells visitors. Limits keep the bill bounded:
a model allowlist, a server-set max_tokens, a request size cap, a daily cap for everyone
together and an hourly cap per visitor. A refusal is plain text the visitor can read.
Visitors can always switch to their own key (BYOK) in the runtime's settings.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import PlainTextResponse, StreamingResponse

from curo import clock
from curo.config import get_settings
from curo.redis_client import get_redis

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/llm", tags=["llm"])

ALLOW_HEADERS = "Content-Type, Authorization"


def _allowed_origin(request: Request) -> str:
    origins = [
        o.strip().rstrip("/") for o in get_settings().agentic_public_origin.split(",") if o.strip()
    ]
    origin = (request.headers.get("origin") or "").rstrip("/")
    if not origins:
        return "*"
    return origin if origin in origins else origins[0]


def _cors(request: Request, response: Response) -> Response:
    response.headers["Access-Control-Allow-Origin"] = _allowed_origin(request)
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = ALLOW_HEADERS
    response.headers["Access-Control-Max-Age"] = "600"
    response.headers["Access-Control-Expose-Headers"] = "X-Nsdeploy-LLM-Route"
    response.headers["Vary"] = "Origin"
    return response


def _refuse(request: Request, status: int, text: str) -> Response:
    return _cors(request, PlainTextResponse(text, status_code=status))


def _upstream_key() -> str:
    s = get_settings()
    if s.llm_proxy_api_key:
        return s.llm_proxy_api_key
    if "googleapis.com" in s.llm_proxy_upstream:
        return s.gemini_api_key
    return s.openrouter_api_key


def _models() -> list[str]:
    return [m.strip() for m in get_settings().llm_proxy_models.split(",") if m.strip()]


def _visitor(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")
    return hashlib.sha256(ip.encode()).hexdigest()[:16]


def _over_limit(request: Request) -> str | None:
    s = get_settings()
    now = clock.now()
    day_key = f"llm:day:{now:%Y%m%d}"
    hour_key = f"llm:visitor:{_visitor(request)}:{now:%Y%m%d%H}"
    try:
        pipe = get_redis().pipeline()
        pipe.incr(day_key)
        pipe.expire(day_key, 2 * 86400)
        pipe.incr(hour_key)
        pipe.expire(hour_key, 2 * 3600)
        day, _, hour, _ = pipe.execute()
    except Exception:  # no counter, no free calls: fail closed rather than spend blind
        log.warning("llm proxy: rate counter unreachable; refusing")
        return (
            "CURO's free AI can't check its allowance right now. Try again in a few minutes, "
            "or add your own key in AI model settings."
        )
    if day > s.llm_proxy_daily_requests:
        return (
            "CURO's free AI allowance for today is used up. Open AI model settings and add "
            "your own key to keep going, or try again tomorrow."
        )
    if hour > s.llm_proxy_visitor_hourly:
        return (
            "You've reached this hour's limit on CURO's free AI. Add your own key in AI "
            "model settings, or try again in an hour."
        )
    return None


class _Tally:
    """How one streamed answer ended, for the log: the finish reason, how much text and how
    many tool calls came back, and the token counts. Never the text itself."""

    def __init__(self) -> None:
        self.buf = b""
        self.finish: str | None = None
        self.chars = 0
        self.tools = 0
        self.usage: dict | None = None

    def feed(self, chunk: bytes) -> None:
        self.buf += chunk
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            line = line.strip()
            if not line.startswith(b"data:"):
                continue
            payload = line[5:].strip()
            if not payload or payload == b"[DONE]":
                continue
            try:
                data = json.loads(payload)
            except ValueError:
                continue
            self.take(data)

    def take(self, data: dict) -> None:
        if isinstance(data.get("usage"), dict):
            self.usage = data["usage"]
        for choice in data.get("choices") or []:
            delta = choice.get("delta") or choice.get("message") or {}
            self.chars += len(delta.get("content") or "")
            self.tools += sum(
                1 for t in delta.get("tool_calls") or [] if (t.get("function") or {}).get("name")
            )
            if choice.get("finish_reason"):
                self.finish = choice["finish_reason"]

    def log(self, model: str | None) -> None:
        if self.buf.strip().startswith(b"{"):  # not streamed: one JSON body
            with contextlib.suppress(ValueError):
                self.take(json.loads(self.buf))
        u = self.usage or {}
        level = logging.WARNING if not self.chars and not self.tools else logging.INFO
        log.log(
            level,
            "llm proxy: model=%s finish=%s text_chars=%d tool_calls=%d tokens in=%s out=%s",
            model,
            self.finish,
            self.chars,
            self.tools,
            u.get("prompt_tokens"),
            u.get("completion_tokens"),
        )


@router.options("/{path:path}")
def preflight(request: Request, path: str) -> Response:
    return _cors(request, Response(status_code=204))


@router.get("/models")
def models(request: Request) -> Response:
    data = {"object": "list", "data": [{"id": m, "object": "model"} for m in _models()]}
    return _cors(request, Response(json.dumps(data), media_type="application/json"))


@router.post("/chat/completions")
async def chat_completions(request: Request) -> Response:
    s = get_settings()
    key = _upstream_key()
    if not key:
        return _refuse(
            request, 503, "CURO's free AI isn't set up yet. Add your own key in AI model settings."
        )
    raw = await request.body()
    if len(raw) > s.llm_proxy_max_body_kb * 1024:
        return _refuse(
            request, 413, "That conversation is too long for CURO's free AI. Start a new one."
        )
    try:
        body = json.loads(raw)
    except ValueError:
        return _refuse(request, 400, "The request wasn't valid JSON.")
    if not isinstance(body, dict) or body.get("model") not in _models():
        return _refuse(request, 400, f"CURO's free AI only runs {', '.join(_models())}.")
    if limit := _over_limit(request):
        return _refuse(request, 429, limit)
    allowed = {
        "model",
        "messages",
        "tools",
        "tool_choice",
        "stream",
        "temperature",
        "top_p",
        "stop",
        "response_format",
        "parallel_tool_calls",
        "reasoning_effort",
    }
    out = {k: v for k, v in body.items() if k in allowed}
    out["max_tokens"] = s.llm_proxy_max_tokens
    google = "googleapis.com" in s.llm_proxy_upstream
    if google and s.llm_proxy_reasoning_effort and "reasoning_effort" not in out:
        # Thinking shares the output cap: keep it short so the answer fits.
        out["reasoning_effort"] = s.llm_proxy_reasoning_effort
    if out.get("stream"):
        out["stream_options"] = {"include_usage": True}
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "X-Title": "CURO Creator Studio",
    }
    if s.agentic_public_origin:
        headers["HTTP-Referer"] = s.agentic_public_origin.split(",")[0].strip()
    url = f"{s.llm_proxy_upstream.rstrip('/')}/chat/completions"
    client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10))
    try:
        upstream = await client.send(
            client.build_request("POST", url, json=out, headers=headers), stream=True
        )
    except httpx.HTTPError:
        await client.aclose()
        return _refuse(request, 502, "CURO's AI provider didn't answer. Try again in a moment.")
    if upstream.status_code >= 400:
        await upstream.aread()
        await upstream.aclose()
        await client.aclose()
        if upstream.status_code == 429:
            return _refuse(
                request,
                429,
                "CURO's free AI quota is used up for now. Try again later, or add your own key "
                "in AI model settings.",
            )
        return _refuse(
            request, 502, f"CURO's AI provider refused the request ({upstream.status_code})."
        )

    model = out.get("model")

    async def relay():
        tally = _Tally()
        try:
            async for chunk in upstream.aiter_bytes():  # decoded: we set our own headers
                tally.feed(chunk)
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()
            tally.log(model)

    response = StreamingResponse(
        relay(),
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "text/event-stream"),
        headers={"Cache-Control": "no-cache", "X-Nsdeploy-LLM-Route": "publisher-funded"},
    )
    return _cors(request, response)
