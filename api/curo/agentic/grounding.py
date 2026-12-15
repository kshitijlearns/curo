"""Per-kind checks that an agent's output rests on real evidence, plus the fields the
server measures itself. Called by workflow.submit before a draft is saved."""

from __future__ import annotations

import re
from typing import Any

import psycopg

from curo.agentic import checks, profile, scoring, sources, timing
from curo.agentic.errors import WorkflowError

# A6 describes delivery, never feelings (the brief: no emotion inference).
_EMOTION = re.compile(
    r"\b(nervous|anxious|anxiety|sad|angry|upset|happy|scared|afraid|fear(ful)?|depressed|"
    r"stressed|emotion(al|s)?|mood|insecure|uncomfortable)\b",
    re.IGNORECASE,
)
# A7 judges readiness, never predicts results.
_PREDICTION = re.compile(
    r"\b(will go viral|go viral|guarantee(d|s)?|will get \d|expected (views|reach|likes)|"
    r"predicted (views|reach|likes|engagement))\b",
    re.IGNORECASE,
)


def _refuse(message: str, **detail) -> WorkflowError:
    return WorkflowError(422, "ungrounded", message, **detail)


def _ref(refs: list[dict], kind: str) -> dict:
    return next(r for r in refs if r["kind"] == kind)


def _payload(conn, project_id, artifact_id) -> dict:
    row = conn.execute(
        "select payload, approval from public.agentic_artifacts where id = %s and project_id = %s",
        (artifact_id, project_id),
    ).fetchone()
    return row


def check_and_enrich(
    conn: psycopg.Connection, project: dict, kind: str, body: dict[str, Any], refs: list[dict]
) -> tuple[dict, list[str]]:
    pid = project["id"]
    fn = globals()[f"_{kind}"]
    return fn(conn, pid, body, refs)


def _creator_profile(conn, pid, body, refs):
    data = profile.profile_data(conn)
    known = {r["shortcode"] for r in data["reels"]}
    cited = {s for p in body["pillars"] for s in p["evidence_reels"]} | {
        s for a in body["audience_signals"] for s in a["evidence_reels"]
    }
    bad = sorted(cited - known)
    if bad:
        raise _refuse("Cite only reels from the collected profile data", unknown_reels=bad)
    for sig in body["audience_signals"]:
        if sig["basis"] == "measured" and not sig["evidence_reels"]:
            raise _refuse(f"A measured signal needs reels as evidence: {sig['signal'][:60]}")
    body["measured"] = data["measured"]  # numbers come from the data, not the model
    body["limitations"] = list(dict.fromkeys(data["limitations"] + body["limitations"]))
    body["handle"] = data["handle"]
    return body, []


def _trend_report(conn, pid, body, refs):
    cited = sorted({s for t in body["trends"] for s in t["source_ids"]})
    found = sources.by_ids(conn, pid, cited)
    bad = [s for s in cited if s not in found]
    if bad:
        raise _refuse("Cite only source ids returned by search_trends", unknown_sources=bad)
    ids = [t["id"] for t in body["trends"]]
    if len(set(ids)) != len(ids):
        raise _refuse("Trend ids must be unique")
    for t in body["trends"]:
        rows = [found[s] for s in t["source_ids"]]
        pubs = [r["published_at"] for r in rows if r["published_at"]]
        t["observed"] = {
            "latest_published_at": max(pubs).isoformat() if pubs else None,
            "retrieved_at": max(r["retrieved_at"] for r in rows).isoformat(),
            "urls": [r["url"] for r in rows if r["url"]][:5],
        }
    return body, cited


def _opportunity_set(conn, pid, body, refs):
    trend_payload = _payload(conn, pid, _ref(refs, "trend_report")["artifact_id"])["payload"]
    trend_ids = {t["id"] for t in trend_payload["trends"]}
    trend_sources = {s for t in trend_payload["trends"] for s in t["source_ids"]}
    known = sources.ids(conn, pid) | profile.reel_shortcodes(conn) | trend_ids
    ids = [o["id"] for o in body["opportunities"]]
    if len(set(ids)) != len(ids):
        raise _refuse("Opportunity ids must be unique")
    for o in body["opportunities"]:
        bad = [t for t in o["trend_ids"] if t not in trend_ids]
        if bad:
            raise _refuse(f"{o['id']}: unknown trend ids", unknown_trends=bad)
        o["score"] = scoring.score_opportunity(o["scores"], known_evidence=known)
        if o["score"]["unknown_evidence"]:
            raise _refuse(
                f"{o['id']}: cite only ids from the tools (sources, reel shortcodes, trend ids)",
                unknown_evidence=o["score"]["unknown_evidence"],
            )
    body["opportunities"].sort(key=lambda o: -o["score"]["weighted_total"])
    body["ranking"] = [o["id"] for o in body["opportunities"]]
    cited = sorted(
        {e for o in body["opportunities"] for c in o["scores"].values() for e in c["evidence"]}
        & (trend_sources | sources.ids(conn, pid))
    )
    return body, cited


def _idea(conn, pid, body, refs):
    row = _payload(conn, pid, _ref(refs, "opportunity_set")["artifact_id"])
    chosen = (row["approval"] or {}).get("selection", {}).get("opportunity_id")
    if body["opportunity_id"] != chosen:
        raise _refuse(f"The idea must build on the opportunity the creator picked ({chosen})")
    return body, []


def _script(conn, pid, body, refs):
    segs = body["segments"]
    ids = [s["id"] for s in segs]
    if len(set(ids)) != len(ids):
        raise _refuse("Segment ids must be unique")
    sections = [s["section"] for s in segs]
    if sections[0] != "hook" or "cta" not in sections:
        raise _refuse("A script starts with a hook segment and has a cta segment")
    cited = sorted({s for c in body["claims"] for s in c["source_ids"]})
    found = sources.by_ids(conn, pid, cited)
    bad = [s for s in cited if s not in found]
    if bad:
        raise _refuse("Cite only source ids returned by research_claims", unknown_sources=bad)
    for c in body["claims"]:
        if c["status"] == "verified" and not c["source_ids"]:
            raise _refuse(f"A verified claim needs a source: {c['text'][:60]}")
    body["timing"] = timing.script_timing(segs, body["target_duration_s"])
    return body, cited


def _storyboard(conn, pid, body, refs):
    script = _payload(conn, pid, _ref(refs, "script")["artifact_id"])["payload"]
    seg_ids = [s["id"] for s in script["segments"]]
    scene_ids = [s["id"] for s in body["scenes"]]
    if len(set(scene_ids)) != len(scene_ids):
        raise _refuse("Scene ids must be unique")
    covered = {s for sc in body["scenes"] for s in sc["segment_ids"]}
    unknown = sorted(covered - set(seg_ids))
    if unknown:
        raise _refuse("Scenes cite segments that aren't in the approved script", unknown=unknown)
    missing = [s for s in seg_ids if s not in covered]
    if missing:
        raise _refuse("Every script segment needs at least one scene", missing_segments=missing)
    prefix = f"agentic/{pid}/images/"
    for sc in body["scenes"]:
        if sc["image_ref"] and not sc["image_ref"].startswith(prefix):
            raise _refuse(f"{sc['id']}: image_ref must come from generate_scene_image")
    body["coverage"] = {"segments": len(seg_ids), "covered": len(seg_ids) - len(missing)}
    return body, []


def _take_review(conn, pid, body, refs):
    script_id = _ref(refs, "script")["artifact_id"]
    take = conn.execute(
        "select * from public.agentic_takes where project_id = %s and id::text = %s",
        (pid, body["take_id"]),
    ).fetchone()
    if take is None or take["status"] != "analysed":
        raise _refuse("Review a take that was uploaded and analysed for this project")
    if str(take["script_artifact_id"]) != script_id:
        raise _refuse("That take was recorded against an older script")
    text = " ".join(
        [body["summary"]] + [f["observation"] + " " + f["suggestion"] for f in body["feedback"]]
    )
    if m := _EMOTION.search(text):
        raise _refuse(f"Describe what was measured, not feelings (found '{m.group(0)}')")
    body["measurements"] = take["measurements"]
    body["take_no"] = take["take_no"]
    return body, []


def _validation_report(conn, pid, body, refs):
    if m := _PREDICTION.search(
        body["summary"] + " " + " ".join(r["reason"] for r in body["routes"])
    ):
        raise _refuse(f"Don't predict results; judge readiness (found '{m.group(0)}')")
    result = checks.run(conn, pid)
    body["checks"] = result["checks"]
    body["readiness"] = result["readiness"]
    body["readiness_basis"] = result["basis"]
    return body, []
