"""CURO's public MCP server (/mcp): stateless tools any agent network can call.

* score_opportunity — the A3 rubric (niche fit 25 %, audience 25 %, timing 20 %,
  differentiation 15 %, feasibility 15 %) with evidence-based confidence.
* estimate_script_timing — words, seconds and start times for each script segment.

Streamable HTTP, JSON-RPC 2.0, protocol 2025-06-18, JSON responses. No user data, no keys,
no cost, so it's open to every origin (CORS).
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request, Response

from curo import __version__
from curo.agentic import scoring, timing

router = APIRouter(tags=["mcp"])

PROTOCOL = "2025-06-18"
CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Accept, MCP-Protocol-Version, Mcp-Session-Id",
    "Access-Control-Expose-Headers": "Mcp-Session-Id",
    "Access-Control-Max-Age": "600",
}

_SCORE = {
    "type": "object",
    "properties": {
        "score": {"type": "number", "minimum": 0, "maximum": 10},
        "evidence": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["score"],
}

TOOLS = [
    {
        "name": "score_opportunity",
        "title": "Score a content opportunity",
        "description": (
            "Weighted 0-100 score for one short-video opportunity from five 0-10 criteria "
            "(niche_fit 25%, audience 25%, timing 20%, differentiation 15%, feasibility 15%). "
            "Confidence is set by how much of the weight is backed by evidence ids; missing "
            "evidence lowers confidence and never raises the score."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {c: _SCORE for c in scoring.WEIGHTS},
            "required": list(scoring.WEIGHTS),
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "estimate_script_timing",
        "title": "Estimate script timing",
        "description": (
            "Estimated seconds, words and start time for each segment of a short-video script "
            "(2.6 words a second plus a beat between sentences), with the total against a target."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "segments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "section": {"type": "string", "enum": ["hook", "body", "cta"]},
                            "text": {"type": "string"},
                        },
                        "required": ["id", "section", "text"],
                    },
                    "minItems": 1,
                    "maxItems": 20,
                },
                "target_duration_s": {"type": "integer", "minimum": 5, "maximum": 180},
            },
            "required": ["segments"],
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
]


def _json(payload: Any, status: int = 200) -> Response:
    return Response(
        json.dumps(payload), status_code=status, media_type="application/json", headers=CORS
    )


def _error(rpc_id, code: int, message: str) -> Response:
    return _json({"jsonrpc": "2.0", "id": rpc_id, "error": {"code": code, "message": message}})


def _call(name: str, args: dict) -> dict:
    if name == "score_opportunity":
        result = scoring.score_opportunity(args, known_evidence=None)
    elif name == "estimate_script_timing":
        segs = args.get("segments")
        if (
            not isinstance(segs, list)
            or not segs
            or len(segs) > 20
            or not all(isinstance(s, dict) and {"id", "section", "text"} <= set(s) for s in segs)
        ):
            raise ValueError("segments: 1-20 objects with id, section and text")
        result = timing.script_timing(segs, args.get("target_duration_s"))
    else:
        raise KeyError(name)
    return {
        "content": [{"type": "text", "text": json.dumps(result)}],
        "structuredContent": result,
        "isError": False,
    }


@router.options("/mcp")
def preflight() -> Response:
    return Response(status_code=204, headers=CORS)


@router.post("/mcp")
async def mcp(request: Request) -> Response:
    raw = await request.body()
    if len(raw) > 64 * 1024:
        return _error(None, -32600, "request too large")
    try:
        msg = json.loads(raw)
    except ValueError:
        return _error(None, -32700, "parse error")
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
        return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "invalid request")
    method, rpc_id, params = msg["method"], msg.get("id"), msg.get("params") or {}
    if rpc_id is None:  # a notification (e.g. notifications/initialized)
        return Response(status_code=202, headers=CORS)
    if method == "initialize":
        return _json(
            {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "protocolVersion": PROTOCOL,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": "curo-creator-tools",
                        "title": "CURO creator tools",
                        "version": __version__,
                    },
                    "instructions": "Stateless scoring and timing tools for short-video planning.",
                },
            }
        )
    if method == "ping":
        return _json({"jsonrpc": "2.0", "id": rpc_id, "result": {}})
    if method == "tools/list":
        return _json({"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": TOOLS}})
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        try:
            result = _call(name, args)
        except KeyError:
            return _error(rpc_id, -32602, f"unknown tool {name!r}")
        except (ValueError, TypeError) as exc:
            result = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        return _json({"jsonrpc": "2.0", "id": rpc_id, "result": result})
    return _error(rpc_id, -32601, f"method not found: {method}")
