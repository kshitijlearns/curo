"""The agent tools that aren't plain saves: evidence gathering, measurements, images, takes.

Each one records what it did in the project trace, and every piece of evidence it returns
is stored with an id that agents can cite.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from curo import clock, providers
from curo.agentic import (
    acoustics,
    checks,
    external,
    profile,
    quota,
    sources,
    timing,
    workflow,
)
from curo.agentic.errors import WorkflowError
from curo.config import get_settings
from curo.providers.public_data import PublicDataError


def _bucket() -> str:
    return get_settings().storage_bucket_agentic


def creator_profile_data(conn: psycopg.Connection, project_id) -> dict:
    p = workflow.get_project(conn, project_id)
    data = profile.profile_data(conn)
    workflow.log(
        conn, p["id"], "A1", "tool", tool="fetch_creator_profile_data", reels=len(data["reels"])
    )
    return data


def search_trends(conn, project_id, queries: list[str], recent_days: int | None = 30) -> dict:
    p = workflow.get_project(conn, project_id)
    queries = [q.strip() for q in queries if q and q.strip()][:4]
    if not queries:
        raise WorkflowError(422, "no_query", "Give one to four search queries")
    results = []
    for q in queries:
        quota.take("search")
        found = external.search(q, max_results=6, recent_days=recent_days)
        results.extend(sources.add(conn, p["id"], found))
    workflow.log(
        conn, p["id"], "A2", "tool", tool="search_trends", queries=queries, results=len(results)
    )
    return {
        "results": results,
        "retrieved_at": clock.now().isoformat(),
        "note": "Cite results by source_id. Snippets are the source's words, not facts.",
    }


def instagram_hashtag(conn, project_id, tag: str) -> dict:
    """Public reels on one hashtag (through Apify). Slow: use for one hashtag at most."""
    p = workflow.get_project(conn, project_id)
    tag = re.sub(r"[^\w]", "", tag.lstrip("#"))[:60]
    if not tag:
        raise WorkflowError(422, "no_tag", "Give one hashtag")
    quota.take("apify")
    try:
        page = providers.get_public_data().get_hashtag_page(tag, limit=20)
    except (PublicDataError, NotImplementedError) as exc:
        raise WorkflowError(
            502, "instagram_failed", f"Instagram hashtag data failed: {exc}"
        ) from exc
    items = [
        {
            "kind": "instagram_reel",
            "provider": "apify",
            "url": r.permalink,
            "title": f"#{tag} reel by @{r.owner_username or 'unknown'}",
            "snippet": r.caption[:400],
            "published_at": r.posted_at,
            "query": f"#{tag}",
            "data": {
                "views": r.views,
                "likes": r.likes,
                "comments": r.comments,
                "duration_s": r.duration_s,
                "audio": r.audio_name,
            },
        }
        for r in page.recent[:20]
    ]
    saved = sources.add(conn, p["id"], items)
    for s, it in zip(saved, items, strict=True):
        s["metrics"] = it["data"]
    workflow.log(conn, p["id"], "A2", "tool", tool="instagram_hashtag", tag=tag, results=len(saved))
    return {"tag": tag, "reels": saved, "retrieved_at": clock.now().isoformat()}


def _search(q: str) -> list[dict]:
    quota.take("search")
    return external.search(q, max_results=4, recent_days=None)


def research_claims(conn, project_id, queries: list[str]) -> dict:
    p = workflow.get_project(conn, project_id)
    queries = [q.strip() for q in queries if q and q.strip()][:4]
    if not queries:
        raise WorkflowError(422, "no_query", "Give one to four claims or questions to check")
    results = []
    for q in queries:
        results.extend(sources.add(conn, p["id"], _search(q)))
    workflow.log(conn, p["id"], "A4", "tool", tool="research_claims", queries=queries)
    return {
        "results": results,
        "note": "Mark a claim verified only if a result supports it; cite its source_id.",
    }


def script_timing(segments: list[dict], target_duration_s: int | None) -> dict:
    for s in segments:
        if not isinstance(s, dict) or not {"id", "section", "text"} <= set(s):
            raise WorkflowError(422, "bad_segments", "Each segment needs id, section and text")
    return timing.script_timing(segments, target_duration_s)


def scene_image(conn, project_id, scene_id: str, prompt: str) -> dict:
    p = workflow.get_project(conn, project_id)
    if p["stage"] != "SCRIPT_APPROVED":
        raise WorkflowError(409, "wrong_stage", "Scene images are made while storyboarding")
    if not re.fullmatch(r"[a-z0-9_-]{1,24}", scene_id or ""):
        raise WorkflowError(422, "bad_scene", "scene_id must be short: letters, digits, - or _")
    data, mime = external.image(
        "Vertical 9:16 storyboard frame for a short video, simple and clear, no text in the image. "
        + prompt[:1500]
    )
    ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(mime, "png")
    path = f"agentic/{p['id']}/images/{scene_id}-{uuid.uuid4().hex[:8]}.{ext}"
    providers.get_storage().put(_bucket(), path, data, mime)
    workflow.log(conn, p["id"], "A5", "tool", tool="generate_scene_image", scene_id=scene_id)
    return {
        "image_ref": path,
        "url": f"/api/v1/agentic/projects/{p['id']}/images/{path.rsplit('/', 1)[1]}",
    }


def read_image(conn, project_id, name: str) -> tuple[bytes, str]:
    p = workflow.get_project(conn, project_id)
    if not re.fullmatch(r"[a-z0-9_-]{1,24}-[0-9a-f]{8}\.(png|jpg|webp)", name):
        raise WorkflowError(404, "not_found", "Image not found")
    path = f"agentic/{p['id']}/images/{name}"
    mime = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}[name.rsplit(".", 1)[1]]
    try:
        return providers.get_storage().get(_bucket(), path), mime
    except Exception as exc:
        raise WorkflowError(404, "not_found", "Image not found") from exc


VISUAL_KEYS = {
    "face_present_ratio": (0, 1),
    "centered_ratio": (0, 1),
    "face_height_ratio": (0, 1),
    "gaze_at_camera_ratio": (0, 1),
    "brightness_mean": (0, 255),
    "brightness_std": (0, 255),
    "frames_analysed": (0, 100000),
}


def _visual(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise WorkflowError(422, "bad_visual", "visual must be JSON") from exc
    out: dict[str, Any] = {}
    for k, (lo, hi) in VISUAL_KEYS.items():
        v = data.get(k)
        if v is None:
            continue
        if not isinstance(v, int | float) or not lo <= v <= hi:
            raise WorkflowError(422, "bad_visual", f"{k} must be between {lo} and {hi}")
        out[k] = round(float(v), 3)
    if out:
        out["basis"] = "measured in the browser with MediaPipe face landmarks; nothing uploaded"
    return out


def add_take(
    conn,
    project_id,
    audio: bytes,
    consent_analysis: bool,
    consent_transcription: bool,
    visual_json: str | None = None,
) -> dict:
    """Store and measure one recorded take. Needs the creator's consent; transcription
    (which sends the audio to Gemini) needs its own."""
    if not consent_analysis:
        raise WorkflowError(
            422, "consent_required", "The creator has to agree before a take is analysed"
        )
    p = workflow.get_project(conn, project_id)
    workflow._writable(p)
    script = workflow.current(conn, p["id"], "script", approved_only=True)
    if script is None:
        raise WorkflowError(409, "missing_input", "Approve a script before recording")
    workflow.begin_recording(conn, p)
    try:
        audio_m = acoustics.analyse(audio)
    except acoustics.AudioError as exc:
        raise WorkflowError(422, "bad_audio", str(exc)) from exc
    transcript = None
    limitations = []
    if consent_transcription:
        try:
            transcript = external.transcribe(audio) or None
        except WorkflowError as exc:
            limitations.append(f"No transcript: {exc.message}")
    else:
        limitations.append("No transcript: the creator didn't allow transcription")
    if transcript:
        audio_m = acoustics.analyse(audio, transcript)
    measurements = {"audio": audio_m, "visual": _visual(visual_json), "limitations": limitations}
    if transcript:
        measurements["alignment"] = acoustics.alignment(script["payload"]["segments"], transcript)
    take_no = conn.execute(
        "select coalesce(max(take_no), 0) + 1 as n from public.agentic_takes where project_id = %s",
        (p["id"],),
    ).fetchone()["n"]
    path = f"agentic/{p['id']}/takes/take-{take_no}-{uuid.uuid4().hex[:8]}.wav"
    providers.get_storage().put(_bucket(), path, audio, "audio/wav")
    row = conn.execute(
        """insert into public.agentic_takes
             (project_id, script_artifact_id, take_no, consent, audio_path, duration_s,
              measurements, transcript, created_at)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning *""",
        (
            p["id"],
            script["id"],
            take_no,
            Jsonb(
                {
                    "analysis": True,
                    "transcription": consent_transcription,
                    "at": clock.now().isoformat(),
                }
            ),
            path,
            audio_m["duration_s"],
            Jsonb(measurements),
            transcript,
            clock.now(),
        ),
    ).fetchone()
    workflow.log(conn, p["id"], "creator", "take_recorded", take_no=take_no)
    return take_view(row)


def take_view(row: dict) -> dict:
    return {
        "take_id": str(row["id"]),
        "take_no": row["take_no"],
        "status": row["status"],
        "script_artifact_id": str(row["script_artifact_id"]),
        "measurements": row["measurements"],
        "transcript": row["transcript"],
    }


def take_measurements(conn, project_id, take_id: str) -> dict:
    p = workflow.get_project(conn, project_id)
    try:
        uuid.UUID(str(take_id))
    except ValueError:
        raise WorkflowError(404, "not_found", "Take not found") from None
    row = conn.execute(
        "select * from public.agentic_takes where project_id = %s and id = %s and status <> 'deleted'",
        (p["id"], take_id),
    ).fetchone()
    if row is None:
        raise WorkflowError(404, "not_found", "Take not found")
    workflow.log(conn, p["id"], "A6", "tool", tool="get_take_measurements", take_no=row["take_no"])
    return take_view(row)


def validation_checks(conn, project_id) -> dict:
    p = workflow.get_project(conn, project_id)
    out = checks.run(conn, p["id"])
    workflow.log(
        conn, p["id"], "A7", "tool", tool="run_validation_checks", readiness=out["readiness"]
    )
    return out
