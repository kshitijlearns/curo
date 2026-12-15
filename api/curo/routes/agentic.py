"""Agentic Creator Studio API (/v1/agentic): what the agent network's site actions call,
plus the creator-only endpoints (approve, reject, resume, cancel) that the UI calls.

Approvals are never exposed as agent tools: the network can draft and send work back, but
only the creator moves a project through a gate.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

import psycopg
from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from pydantic import BaseModel, Field

from curo import clock
from curo.agentic import quota, tools, workflow
from curo.agentic.errors import WorkflowError
from curo.agentic.stages import KINDS
from curo.auth import User, current_user
from curo.db import creator_session
from curo.queue import enqueue
from curo.routes.deps import require_creator, rls_conn
from curo.schemas.api import UsernameIn

router = APIRouter(prefix="/v1/agentic", tags=["agentic"])

MAX_TAKE_BYTES = 20 * 1024 * 1024


class ProjectIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class ArtifactIn(BaseModel):
    payload: dict[str, Any]


class ApproveIn(BaseModel):
    selection: dict[str, Any] | None = None
    note: str | None = Field(default=None, max_length=500)
    override: bool = False


class RejectIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class RevisionIn(BaseModel):
    kind: Literal[
        "creator_profile",
        "trend_report",
        "opportunity_set",
        "idea",
        "script",
        "storyboard",
        "take_review",
        "validation_report",
    ]
    reason: str = Field(min_length=1, max_length=600)
    requested_by: Literal["creator", "A0", "A1", "A2", "A3", "A4", "A5", "A6", "A7"] = "A7"


class QueriesIn(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=4)
    recent_days: int | None = Field(default=30, ge=1, le=365)


class HashtagIn(BaseModel):
    tag: str = Field(min_length=1, max_length=60)


class TimingIn(BaseModel):
    segments: list[dict[str, Any]] = Field(min_length=1, max_length=20)
    target_duration_s: int | None = Field(default=None, ge=5, le=180)


class SceneImageIn(BaseModel):
    scene_id: str
    prompt: str = Field(min_length=1, max_length=1500)


# ------------------------------------------------------------------ data collection (A1)
@router.post("/profile/collect", status_code=status.HTTP_202_ACCEPTED)
def collect_profile(body: UsernameIn, user: User = Depends(current_user)) -> dict:
    """Read the creator's public Instagram (profile + 30 latest reels) through Apify.
    Never asks for an Instagram login."""
    quota.take("apify")
    with creator_session(user.id) as conn:
        creator = conn.execute(
            """insert into public.creators as c (user_id, ig_username) values (auth.uid(), %s)
               on conflict (user_id) do update set ig_username = excluded.ig_username,
                 account_id = case when c.ig_username = excluded.ig_username then c.account_id end
               returning id""",
            (body.username,),
        ).fetchone()
    now = clock.now()
    job_id = enqueue(
        "agentic_collect_profile",
        {"username": body.username},
        creator_id=creator["id"],
        idempotency_key=f"agentic-collect:{creator['id']}:{body.username}:{now:%Y%m%dT%H%M}",
    )
    return {"job_id": str(job_id), "username": body.username}


# ------------------------------------------------------------------ projects
@router.get("/projects")
def list_projects(conn: psycopg.Connection = Depends(rls_conn)) -> list[dict]:
    return [
        {
            "id": str(p["id"]),
            "title": p["title"],
            "stage": p["stage"],
            "status": p["status"],
            "updated_at": p["updated_at"].isoformat(),
        }
        for p in workflow.list_projects(conn)
    ]


@router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(body: ProjectIn, conn: psycopg.Connection = Depends(rls_conn)) -> dict:
    creator = require_creator(conn)
    p = workflow.create_project(conn, creator["id"], body.title)
    return workflow.state(conn, p["id"])


@router.get("/projects/{project_id}")
def get_state(project_id: str, conn: psycopg.Connection = Depends(rls_conn)) -> dict:
    return workflow.state(conn, project_id)


@router.get("/projects/{project_id}/events")
def get_events(
    project_id: str, after: int = 0, conn: psycopg.Connection = Depends(rls_conn)
) -> list[dict]:
    return workflow.events(conn, project_id, after)


@router.post("/projects/{project_id}/cancel")
def cancel(project_id: str, conn: psycopg.Connection = Depends(rls_conn)) -> dict:
    return workflow.cancel(conn, project_id)


@router.post("/projects/{project_id}/resume")
def resume(project_id: str, conn: psycopg.Connection = Depends(rls_conn)) -> dict:
    return workflow.resume(conn, project_id)


# ------------------------------------------------------------------ artifacts
@router.post("/projects/{project_id}/artifacts/{kind}", status_code=status.HTTP_201_CREATED)
def save_artifact(
    project_id: str, kind: str, body: ArtifactIn, conn: psycopg.Connection = Depends(rls_conn)
) -> dict:
    if kind not in KINDS:
        raise WorkflowError(404, "bad_kind", f"Unknown artifact kind {kind!r}")
    row = workflow.submit(conn, project_id, kind, body.payload)
    return workflow.public_artifact(row)


@router.get("/projects/{project_id}/artifacts/{artifact_id}")
def get_artifact(
    project_id: str, artifact_id: str, conn: psycopg.Connection = Depends(rls_conn)
) -> dict:
    p = workflow.get_project(conn, project_id)
    return workflow.public_artifact(workflow.artifact(conn, p["id"], artifact_id))


@router.post("/projects/{project_id}/artifacts/{artifact_id}/approve")
def approve(
    project_id: str, artifact_id: str, body: ApproveIn, conn: psycopg.Connection = Depends(rls_conn)
) -> dict:
    workflow.approve(conn, project_id, artifact_id, body.selection, body.note, body.override)
    return workflow.state(conn, project_id)


@router.post("/projects/{project_id}/artifacts/{artifact_id}/reject")
def reject(
    project_id: str, artifact_id: str, body: RejectIn, conn: psycopg.Connection = Depends(rls_conn)
) -> dict:
    workflow.reject(conn, project_id, artifact_id, body.note)
    return workflow.state(conn, project_id)


@router.post("/projects/{project_id}/revisions")
def request_revision(
    project_id: str, body: RevisionIn, conn: psycopg.Connection = Depends(rls_conn)
) -> dict:
    return workflow.request_revision(conn, project_id, body.kind, body.reason, body.requested_by)


# ------------------------------------------------------------------ tools
@router.get("/projects/{project_id}/tools/profile_data")
def profile_data(project_id: str, conn: psycopg.Connection = Depends(rls_conn)) -> dict:
    return tools.creator_profile_data(conn, project_id)


@router.post("/projects/{project_id}/tools/search_trends")
def search_trends(
    project_id: str, body: QueriesIn, conn: psycopg.Connection = Depends(rls_conn)
) -> dict:
    return tools.search_trends(conn, project_id, body.queries, body.recent_days)


@router.post("/projects/{project_id}/tools/instagram_hashtag")
def instagram_hashtag(
    project_id: str, body: HashtagIn, conn: psycopg.Connection = Depends(rls_conn)
) -> dict:
    return tools.instagram_hashtag(conn, project_id, body.tag)


@router.post("/projects/{project_id}/tools/research_claims")
def research_claims(
    project_id: str, body: QueriesIn, conn: psycopg.Connection = Depends(rls_conn)
) -> dict:
    return tools.research_claims(conn, project_id, body.queries)


@router.post("/projects/{project_id}/tools/script_timing")
def script_timing(
    project_id: str, body: TimingIn, conn: psycopg.Connection = Depends(rls_conn)
) -> dict:
    workflow.get_project(conn, project_id)
    return tools.script_timing(body.segments, body.target_duration_s)


@router.post("/projects/{project_id}/tools/scene_image")
def scene_image(
    project_id: str, body: SceneImageIn, conn: psycopg.Connection = Depends(rls_conn)
) -> dict:
    return tools.scene_image(conn, project_id, body.scene_id, body.prompt)


@router.get("/projects/{project_id}/images/{name}")
def image(project_id: str, name: str, conn: psycopg.Connection = Depends(rls_conn)) -> Response:
    data, mime = tools.read_image(conn, project_id, name)
    return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})


@router.post("/projects/{project_id}/takes", status_code=status.HTTP_201_CREATED)
async def add_take(
    project_id: str,
    audio: Annotated[UploadFile, File()],
    consent_analysis: Annotated[bool, Form()],
    consent_transcription: Annotated[bool, Form()] = False,
    visual: Annotated[str | None, Form()] = None,
    user: User = Depends(current_user),
) -> dict:
    data = await audio.read(MAX_TAKE_BYTES + 1)
    if len(data) > MAX_TAKE_BYTES:
        raise WorkflowError(413, "too_large", "Takes are limited to 20 MB")
    with creator_session(user.id) as conn:
        return tools.add_take(
            conn, project_id, data, consent_analysis, consent_transcription, visual
        )


@router.get("/projects/{project_id}/takes/{take_id}")
def get_take(project_id: str, take_id: str, conn: psycopg.Connection = Depends(rls_conn)) -> dict:
    return tools.take_measurements(conn, project_id, take_id)


@router.post("/projects/{project_id}/tools/validation_checks")
def validation_checks(project_id: str, conn: psycopg.Connection = Depends(rls_conn)) -> dict:
    return tools.validation_checks(conn, project_id)
