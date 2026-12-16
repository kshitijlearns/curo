"""Agentic Creator Studio: the full journey through every gate, and the guards around it.

Instagram data comes from the labelled mock provider (MOCK_MODE in tests). Web search,
images and transcription are replaced by fakes marked FAKE below; no outside service is
called.
"""

from __future__ import annotations

import io
import math
import struct
import wave

import pytest
from fastapi.testclient import TestClient

from curo import clock
from curo.agentic import external
from curo.main import create_app
from curo.providers.public_data.mock import MockPublicDataProvider

pytestmark = pytest.mark.db
ANCHOR = MockPublicDataProvider().anchor
HANDLE = "curo.demo"


# ------------------------------------------------------------------ FAKE outside services
def fake_search(query, max_results=6, recent_days=None):  # FAKE: test double, not real data
    return [
        {
            "kind": "web",
            "provider": "mock",
            "url": f"https://example.test/{abs(hash(query)) % 1000}/{i}",
            "title": f"FAKE result {i} for {query}",
            "snippet": "FAKE snippet used only in tests",
            "published_at": ANCHOR,
            "query": query,
        }
        for i in range(2)
    ]


def fake_image(prompt):  # FAKE: a 1x1 PNG
    return (b"\x89PNG\r\n\x1a\nFAKE", "image/png")


def fake_transcribe(wav):  # FAKE transcript
    return "Stop scrolling this Ganpati decor takes five minutes. Grab paper flowers and lights. Follow for part two."


@pytest.fixture(autouse=True)
def _fakes():
    external.search, external.image, external.transcribe = fake_search, fake_image, fake_transcribe
    yield
    external.reset()


def sign_in(client: TestClient, email: str) -> TestClient:
    code = client.post("/v1/auth/otp", json={"email": email}).json()["dev_code"]
    token = client.post("/v1/auth/verify", json={"email": email, "code": code}).json()
    client.headers["Authorization"] = f"Bearer {token['access_token']}"
    return client


@pytest.fixture
def creator(db):
    with clock.frozen_at(ANCHOR):
        c = sign_in(TestClient(create_app()), "agentic@curo.local")
        res = c.post("/v1/agentic/profile/collect", json={"username": HANDLE})
        assert res.status_code == 202, res.text
        job = c.get(f"/v1/jobs/{res.json()['job_id']}").json()
        assert job["status"] == "succeeded", job
        yield c


def ok(res, code=200):
    assert res.status_code == code, res.text
    return res.json()


def refused(res, code, err):
    assert res.status_code == code, res.text
    assert res.json()["detail"]["code"] == err, res.text
    return res.json()["detail"]


def wav(seconds=6.0, rate=16000, gap=(2.0, 3.2)):
    """A synthetic 'voice': a wobbling 140 Hz tone with a silent gap."""
    frames = bytearray()
    phase = 0.0
    for i in range(int(seconds * rate)):
        t = i / rate
        silent = gap[0] <= t < gap[1]
        phase += 2 * math.pi * (140 + 30 * math.sin(2 * math.pi * 0.5 * t)) / rate
        v = 0 if silent else int(9000 * math.sin(phase))
        frames += struct.pack("<h", v)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return buf.getvalue()


# ------------------------------------------------------------------ payload builders
def profile_payload(data):
    reels = data["reels"]
    return {
        "niche": "festive home decor",
        "pillars": [
            {
                "name": "Quick decor",
                "description": "Fast festive setups",
                "evidence_reels": [reels[0]["shortcode"]],
            }
        ],
        "audience_signals": [
            {
                "signal": "Saves on tutorials",
                "basis": "measured",
                "evidence_reels": [reels[1]["shortcode"]],
            }
        ],
        "confidence": "medium",
    }


def trend_payload(results):
    return {
        "trends": [
            {
                "id": "ganpati-diy",
                "title": "DIY Ganpati decor",
                "summary": "Low-cost decor reels",
                "relevance": "Matches the niche",
                "source_ids": [results[0]["source_id"]],
                "confidence": "medium",
            }
        ]
    }


def opp_payload(results, shortcode):
    crit = {
        c: {"score": 7, "rationale": "ok", "evidence": [results[0]["source_id"]]}
        for c in ("niche_fit", "audience", "timing", "differentiation")
    }
    crit["feasibility"] = {"score": 8, "rationale": "home setup", "evidence": [shortcode]}
    return {
        "opportunities": [
            {
                "id": "five-min-decor",
                "title": "Five-minute decor",
                "angle": "Speed run",
                "trend_ids": ["ganpati-diy"],
                "scores": crit,
            },
            {
                "id": "budget",
                "title": "Budget decor",
                "angle": "Under 500 rupees",
                "trend_ids": ["ganpati-diy"],
                "scores": {c: {"score": 5, "rationale": "thin", "evidence": []} for c in crit},
            },
        ]
    }


SCRIPT = {
    "title": "Five-minute Ganpati decor",
    "target_duration_s": 20,
    "segments": [
        {
            "id": "s1",
            "section": "hook",
            "text": "Stop scrolling: this Ganpati decor takes five minutes.",
        },
        {"id": "s2", "section": "body", "text": "Grab paper flowers and fairy lights."},
        {"id": "s3", "section": "cta", "text": "Follow for part two."},
    ],
    "claims": [],
}


def advance_to_script(c):
    pid = ok(c.post("/v1/agentic/projects", json={"title": "Ganpati reel"}), 201)["project"]["id"]
    base = f"/v1/agentic/projects/{pid}"
    data = ok(c.get(f"{base}/tools/profile_data"))
    assert data["measured"]["reels_analysed"] > 0 and data["handle"] == HANDLE
    prof = ok(
        c.post(f"{base}/artifacts/creator_profile", json={"payload": profile_payload(data)}), 201
    )
    assert prof["payload"]["measured"]["reels_analysed"] == data["measured"]["reels_analysed"]
    ok(c.post(f"{base}/artifacts/{prof['id']}/approve", json={}))
    results = ok(c.post(f"{base}/tools/search_trends", json={"queries": ["ganpati decor reels"]}))[
        "results"
    ]
    ok(c.post(f"{base}/artifacts/trend_report", json={"payload": trend_payload(results)}), 201)
    opp = ok(
        c.post(
            f"{base}/artifacts/opportunity_set",
            json={"payload": opp_payload(results, data["reels"][0]["shortcode"])},
        ),
        201,
    )
    top = opp["payload"]["opportunities"][0]
    assert opp["payload"]["ranking"][0] == "five-min-decor"
    assert top["score"]["weighted_total"] == pytest.approx(71.5)
    assert top["score"]["confidence"] == "high"
    assert opp["payload"]["opportunities"][1]["score"]["confidence"] == "low"
    refused(c.post(f"{base}/artifacts/{opp['id']}/approve", json={}), 422, "selection_required")
    ok(
        c.post(
            f"{base}/artifacts/{opp['id']}/approve",
            json={"selection": {"opportunity_id": "five-min-decor"}},
        )
    )
    idea = ok(
        c.post(
            f"{base}/artifacts/idea",
            json={
                "payload": {
                    "opportunity_id": "five-min-decor",
                    "title": "Speed decor",
                    "premise": "Decor in 5 minutes",
                    "hook_options": ["Five minutes. Go."],
                    "format": "talking head",
                    "why_it_fits": "Niche",
                }
            },
        ),
        201,
    )
    ok(c.post(f"{base}/artifacts/{idea['id']}/approve", json={}))
    script = ok(c.post(f"{base}/artifacts/script", json={"payload": SCRIPT}), 201)
    assert script["payload"]["timing"]["total_seconds"] > 0
    ok(c.post(f"{base}/artifacts/{script['id']}/approve", json={}))
    return pid, base


def test_the_full_journey_passes_every_gate_only_on_approval(creator):
    c = creator
    _pid, base = advance_to_script(c)
    assert ok(c.get(base))["project"]["stage"] == "SCRIPT_APPROVED"

    img = ok(c.post(f"{base}/tools/scene_image", json={"scene_id": "sc1", "prompt": "marigolds"}))
    assert c.get(img["url"].removeprefix("/api")).status_code == 200
    board = {
        "scenes": [
            {
                "id": "sc1",
                "segment_ids": ["s1"],
                "shot": "close-up",
                "visual": "Creator to camera",
                "image_ref": img["image_ref"],
                "fallback_text": "Face to camera",
            },
            {
                "id": "sc2",
                "segment_ids": ["s2", "s3"],
                "shot": "wide",
                "visual": "Hands arranging",
                "fallback_text": "Decor close-ups",
            },
        ]
    }
    sb = ok(c.post(f"{base}/artifacts/storyboard", json={"payload": board}), 201)
    ok(c.post(f"{base}/artifacts/{sb['id']}/approve", json={}))

    take = ok(
        c.post(
            f"{base}/takes",
            data={
                "consent_analysis": "true",
                "consent_transcription": "true",
                "visual": '{"face_present_ratio": 0.95}',
            },
            files={"audio": ("t.wav", wav(), "audio/wav")},
        ),
        201,
    )
    m = take["measurements"]
    assert m["audio"]["pauses"]["count"] >= 1 and m["audio"]["pauses"]["longest_s"] >= 1.0
    assert 120 < m["audio"]["pitch"]["median_hz"] < 180
    assert m["alignment"]["overall"] > 0.7
    assert ok(c.get(base))["project"]["stage"] == "RECORDING"

    review = {
        "take_id": take["take_id"],
        "summary": "Clear pacing",
        "feedback": [
            {
                "area": "pauses",
                "observation": "One 1.2 s pause after the hook",
                "suggestion": "Shorten it",
            }
        ],
    }
    bad = {**review, "summary": "You seem nervous"}
    refused(c.post(f"{base}/artifacts/take_review", json={"payload": bad}), 422, "ungrounded")
    tr = ok(c.post(f"{base}/artifacts/take_review", json={"payload": review}), 201)
    ok(c.post(f"{base}/artifacts/{tr['id']}/approve", json={}))
    assert ok(c.get(base))["project"]["stage"] == "VALIDATION"

    refused(
        c.post(
            f"{base}/artifacts/validation_report",
            json={"payload": {"summary": "This will go viral"}},
        ),
        422,
        "ungrounded",
    )
    vr = ok(
        c.post(
            f"{base}/artifacts/validation_report",
            json={"payload": {"summary": "Ready with small notes"}},
        ),
        201,
    )
    assert vr["payload"]["readiness"] in ("ready", "nearly_ready")
    assert {ch["id"] for ch in vr["payload"]["checks"]} >= {"hook", "claims", "storyboard", "cta"}
    state = ok(c.post(f"{base}/artifacts/{vr['id']}/approve", json={}))
    assert state["project"]["stage"] == "READY" and state["project"]["status"] == "ready"
    events = ok(c.get(f"{base}/events"))
    assert [e["event"] for e in events].count("approved") == 7


def test_agents_cannot_skip_stages_or_cite_what_tools_never_returned(creator):
    c = creator
    pid = ok(c.post("/v1/agentic/projects", json={"title": "x"}), 201)["project"]["id"]
    base = f"/v1/agentic/projects/{pid}"
    refused(c.post(f"{base}/artifacts/script", json={"payload": SCRIPT}), 409, "wrong_stage")
    data = ok(c.get(f"{base}/tools/profile_data"))
    p = profile_payload(data)
    p["pillars"][0]["evidence_reels"] = ["made-up"]
    refused(c.post(f"{base}/artifacts/creator_profile", json={"payload": p}), 422, "ungrounded")
    refused(
        c.post(f"{base}/artifacts/creator_profile", json={"payload": {"niche": "x"}}),
        422,
        "invalid_payload",
    )
    prof = ok(
        c.post(f"{base}/artifacts/creator_profile", json={"payload": profile_payload(data)}), 201
    )
    ok(c.post(f"{base}/artifacts/{prof['id']}/approve", json={}))
    t = trend_payload([{"source_id": "00000000-0000-0000-0000-000000000000"}])
    refused(c.post(f"{base}/artifacts/trend_report", json={"payload": t}), 422, "ungrounded")


def test_a_newer_upstream_version_makes_a_draft_stale(creator):
    c = creator
    pid = ok(c.post("/v1/agentic/projects", json={"title": "x"}), 201)["project"]["id"]
    base = f"/v1/agentic/projects/{pid}"
    data = ok(c.get(f"{base}/tools/profile_data"))
    prof = ok(
        c.post(f"{base}/artifacts/creator_profile", json={"payload": profile_payload(data)}), 201
    )
    ok(c.post(f"{base}/artifacts/{prof['id']}/approve", json={}))
    results = ok(c.post(f"{base}/tools/search_trends", json={"queries": ["q"]}))["results"]
    ok(c.post(f"{base}/artifacts/trend_report", json={"payload": trend_payload(results)}), 201)
    opp = ok(
        c.post(
            f"{base}/artifacts/opportunity_set",
            json={"payload": opp_payload(results, data["reels"][0]["shortcode"])},
        ),
        201,
    )
    ok(c.post(f"{base}/artifacts/trend_report", json={"payload": trend_payload(results)}), 201)
    stale = ok(c.get(f"{base}/artifacts/{opp['id']}"))
    assert stale["status"] == "stale" and "newer trend report" in stale["stale_reason"]
    refused(
        c.post(
            f"{base}/artifacts/{opp['id']}/approve",
            json={"selection": {"opportunity_id": "budget"}},
        ),
        409,
        "not_draft",
    )


def test_a_script_revision_invalidates_storyboard_and_takes_and_revisions_are_bounded(creator):
    c = creator
    _pid, base = advance_to_script(c)
    sb = ok(
        c.post(
            f"{base}/artifacts/storyboard",
            json={
                "payload": {
                    "scenes": [
                        {
                            "id": "a",
                            "segment_ids": ["s1", "s2", "s3"],
                            "shot": "wide",
                            "visual": "v",
                            "fallback_text": "f",
                        }
                    ]
                }
            },
        ),
        201,
    )
    ok(c.post(f"{base}/artifacts/{sb['id']}/approve", json={}))
    ok(
        c.post(
            f"{base}/takes",
            data={"consent_analysis": "true"},
            files={"audio": ("t.wav", wav(), "audio/wav")},
        ),
        201,
    )
    state = ok(c.post(f"{base}/revisions", json={"kind": "script", "reason": "hook too long"}))
    assert state["project"]["stage"] == "IDEA_APPROVED"
    assert state["artifacts"]["storyboard"]["latest"]["status"] == "stale"
    assert all(t["status"] == "stale" for t in state["takes"])
    # A storyboard can't be made against the old script now.
    refused(
        c.post(f"{base}/artifacts/storyboard", json={"payload": {"scenes": []}}), 409, "wrong_stage"
    )
    for _ in range(5):
        ok(c.post(f"{base}/revisions", json={"kind": "script", "reason": "again"}))
    refused(
        c.post(f"{base}/revisions", json={"kind": "script", "reason": "again"}),
        409,
        "revision_limit",
    )
    assert ok(c.get(base))["project"]["status"] == "blocked"
    refused(c.post(f"{base}/artifacts/script", json={"payload": SCRIPT}), 409, "blocked")
    assert ok(c.post(f"{base}/resume"))["project"]["status"] == "active"
    ok(c.post(f"{base}/artifacts/script", json={"payload": SCRIPT}), 201)


def test_takes_need_consent_and_unverified_claims_fail_validation(creator):
    c = creator
    pid = ok(c.post("/v1/agentic/projects", json={"title": "x"}), 201)["project"]["id"]
    base = f"/v1/agentic/projects/{pid}"
    refused(
        c.post(
            f"{base}/takes",
            data={"consent_analysis": "false"},
            files={"audio": ("t.wav", wav(1.0), "audio/wav")},
        ),
        422,
        "consent_required",
    )
    bad_claim = {**SCRIPT, "claims": [{"text": "90% of people", "status": "verified"}]}
    _pid, base = advance_to_script(c)
    refused(
        c.post(f"{base}/revisions", json={"kind": "take_review", "reason": "x"}), 409, "not_reached"
    )
    ok(
        c.post(
            f"{base}/revisions", json={"kind": "script", "reason": "x", "requested_by": "creator"}
        )
    )
    refused(c.post(f"{base}/artifacts/script", json={"payload": bad_claim}), 422, "ungrounded")


def test_projects_are_private_to_their_creator(creator, db):
    pid = ok(creator.post("/v1/agentic/projects", json={"title": "mine"}), 201)["project"]["id"]
    with clock.frozen_at(ANCHOR):
        other = sign_in(TestClient(create_app()), "other@curo.local")
        assert other.get(f"/v1/agentic/projects/{pid}").status_code == 404
        assert other.get("/v1/agentic/projects").json() == []


# ------------------------------------------------------------------ MCP and the model proxy
def test_mcp_server_lists_and_runs_its_tools(db):
    c = TestClient(create_app())
    pre = c.options(
        "/mcp", headers={"Origin": "https://other.example", "Access-Control-Request-Method": "POST"}
    )
    # (in tests the dev CORS middleware answers preflights; in production the route does)
    assert pre.status_code in (200, 204) and pre.headers["access-control-allow-origin"] in (
        "*",
        "https://other.example",
    )
    init = ok(
        c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    )
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert (
        c.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code
        == 202
    )
    tools = ok(c.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))["result"][
        "tools"
    ]
    assert {t["name"] for t in tools} == {"score_opportunity", "estimate_script_timing"}
    args = {
        k: {"score": 10, "evidence": ["x"]}
        for k in ("niche_fit", "audience", "timing", "differentiation", "feasibility")
    }
    res = ok(
        c.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "score_opportunity", "arguments": args},
            },
        )
    )
    assert res["result"]["structuredContent"]["weighted_total"] == 100.0
    bad = ok(
        c.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "score_opportunity", "arguments": {}},
            },
        )
    )
    assert bad["result"]["isError"] is True
    assert (
        ok(c.post("/mcp", json={"jsonrpc": "2.0", "id": 5, "method": "nope"}))["error"]["code"]
        == -32601
    )


def test_the_model_proxy_refuses_in_plain_text_and_streams_when_allowed(db, monkeypatch, caplog):
    import logging

    import httpx

    caplog.set_level(logging.INFO, logger="curo.routes.llm_proxy")

    from curo.config import get_settings
    from curo.routes import llm_proxy

    c = TestClient(create_app())
    body = {
        "model": "gemini-3.8-flash",
        "messages": [{"role": "user", "content": "hi"}],
        "stream": True,
    }
    r = c.post("/v1/llm/chat/completions", json=body)
    assert r.status_code == 503 and r.headers["content-type"].startswith("text/plain")
    assert r.headers["access-control-allow-origin"] == "*"

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("LLM_PROXY_VISITOR_HOURLY", "1")
    get_settings.cache_clear()
    seen = {}

    def upstream(request: httpx.Request) -> httpx.Response:  # FAKE OpenRouter
        import json

        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=b'data: {"choices":[{"delta":{"content":"hello"}}]}\n\n'
            b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],'
            b'"usage":{"prompt_tokens":5,"completion_tokens":1}}\n\ndata: [DONE]\n\n',
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        llm_proxy.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(upstream))
    )
    assert (
        c.post("/v1/llm/chat/completions", json={**body, "model": "openai/gpt-x"}).status_code
        == 400
    )
    r = c.post("/v1/llm/chat/completions", json={**body, "max_tokens": 99999})
    assert r.status_code == 200 and b"hello" in r.content
    assert seen["auth"] == "Bearer test-key" and seen["body"]["max_tokens"] == 8192
    # Thinking shares Gemini's output cap, so the proxy keeps it low and asks for usage.
    assert seen["body"]["reasoning_effort"] == "low"
    assert seen["body"]["stream_options"] == {"include_usage": True}
    assert "hello" not in caplog.text  # the log says how the answer ended, never what it said
    assert "finish=stop text_chars=5 tool_calls=0 tokens in=5 out=1" in caplog.text
    r = c.post("/v1/llm/chat/completions", json=body)
    assert r.status_code == 429 and "limit" in r.text
    pre = c.options(
        "/v1/llm/chat/completions",
        headers={"Origin": "https://x", "Access-Control-Request-Method": "POST"},
    )
    assert pre.status_code in (200, 204)


def test_the_model_proxy_fails_closed_when_its_counter_is_down(db, monkeypatch):
    from curo.config import get_settings
    from curo.routes import llm_proxy

    def no_redis():
        raise ConnectionError("down")

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    get_settings.cache_clear()
    monkeypatch.setattr(llm_proxy, "get_redis", no_redis)
    try:
        r = TestClient(create_app()).post(
            "/v1/llm/chat/completions",
            json={"model": "gemini-3.8-flash", "messages": [{"role": "user", "content": "hi"}]},
        )
        assert r.status_code == 429 and "allowance" in r.text
    finally:
        get_settings.cache_clear()


def test_free_quota_caps_refuse_with_a_clear_message(creator, monkeypatch):
    from curo.config import get_settings
    from curo.redis_client import get_redis

    monkeypatch.setenv("AGENTIC_SEARCH_DAILY", "1")
    get_settings.cache_clear()
    for key in get_redis().scan_iter("agentic:quota:search:*"):
        get_redis().delete(key)
    try:
        c = creator
        pid = ok(c.post("/v1/agentic/projects", json={"title": "Quota"}), 201)["project"]["id"]
        base = f"/v1/agentic/projects/{pid}"
        data = ok(c.get(f"{base}/tools/profile_data"))
        prof = ok(
            c.post(f"{base}/artifacts/creator_profile", json={"payload": profile_payload(data)}),
            201,
        )
        ok(c.post(f"{base}/artifacts/{prof['id']}/approve", json={}))
        ok(c.post(f"{base}/tools/search_trends", json={"queries": ["one"]}))
        refused(
            c.post(f"{base}/tools/search_trends", json={"queries": ["two"]}),
            429,
            "free_quota_used",
        )
    finally:
        get_settings.cache_clear()


def test_the_studio_page_has_the_current_payload_schemas():
    from pathlib import Path

    from curo.agentic import action_schemas

    page = Path(__file__).resolve().parents[2] / "web" / "public" / "studio" / "schemas.js"
    assert page.read_text() == action_schemas.render(), (
        "Regenerate: python -m curo.agentic.action_schemas > ../web/public/studio/schemas.js"
    )


def test_the_model_proxy_warns_when_an_answer_comes_back_empty(caplog):
    import logging

    from curo.routes.llm_proxy import _Tally

    caplog.set_level(logging.INFO, logger="curo.routes.llm_proxy")
    tally = _Tally()
    tally.feed(b'data: {"choices":[{"delta":{},"finish_reason":"len')
    tally.feed(b'gth"}],"usage":{"prompt_tokens":900,"completion_tokens":0}}\n\ndata: [DONE]\n\n')
    tally.log("gemini-3.8-flash")
    rec = caplog.records[-1]
    assert rec.levelno == logging.WARNING
    assert "finish=length text_chars=0 tool_calls=0 tokens in=900 out=0" in rec.getMessage()


def test_the_model_proxy_retries_a_refused_prompt_once_then_says_so(db, monkeypatch):
    import json

    import httpx

    from curo.config import get_settings
    from curo.redis_client import get_redis
    from curo.routes import llm_proxy

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("LLM_PROXY_BUSY_PAUSE_S", "0")
    get_settings.cache_clear()
    for key in get_redis().scan_iter("llm:*"):
        get_redis().delete(key)
    asked = []
    blocks = {"gemini-3.5-flash-lite"}
    busy = set()
    once = set()
    refused_sse = (
        b'data: {"choices":[{"delta":{},"finish_reason":"content_filter: PROHIBITED_CONTENT"}]}'
        b"\n\ndata: [DONE]\n\n"
    )
    answer_sse = b'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\n'

    def upstream(request: httpx.Request) -> httpx.Response:  # FAKE Gemini
        model = json.loads(request.content)["model"]
        asked.append(model)
        if model in busy:
            return httpx.Response(503, json={"error": {"message": "overloaded"}})
        if model in once:
            once.discard(model)
            return httpx.Response(503, json={"error": {"message": "overloaded"}})
        content = refused_sse if model in blocks else answer_sse
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)

    real = httpx.AsyncClient
    monkeypatch.setattr(
        llm_proxy.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(upstream))
    )
    body = {"model": "gemini-3.5-flash-lite", "messages": [{"role": "user", "content": "x"}]}
    try:
        c = TestClient(create_app())
        r = c.post("/v1/llm/chat/completions", json={**body, "stream": True})
        assert r.status_code == 200 and b'"ok"' in r.content
        assert asked == ["gemini-3.5-flash-lite", "gemini-3.8-flash"]

        blocks.add("gemini-3.8-flash")
        asked.clear()
        r = c.post("/v1/llm/chat/completions", json={**body, "stream": True})
        assert r.status_code == 200 and b"safety filter" in r.content and b"[DONE]" in r.content
        assert asked == ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
        r = c.post("/v1/llm/chat/completions", json=body)  # not streamed: one JSON answer
        msg = r.json()["choices"][0]["message"]
        assert msg["role"] == "assistant" and "safety filter" in msg["content"]

        # A busy model is asked once more, then the other model gets one try.
        blocks.clear()
        busy.add("gemini-3.5-flash-lite")
        asked.clear()
        r = c.post("/v1/llm/chat/completions", json={**body, "stream": True})
        assert r.status_code == 200 and b'"ok"' in r.content
        assert asked == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.8-flash"]
        # Busy only once: the second ask on the same model answers.
        once.add("gemini-3.5-flash-lite")
        busy.clear()
        asked.clear()
        r = c.post("/v1/llm/chat/completions", json={**body, "stream": True})
        assert r.status_code == 200 and b'"ok"' in r.content
        assert asked == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite"]
        busy.update({"gemini-3.5-flash-lite", "gemini-3.8-flash"})
        r = c.post("/v1/llm/chat/completions", json={**body, "stream": True})
        assert r.status_code == 502 and "503" in r.text
    finally:
        get_settings.cache_clear()
