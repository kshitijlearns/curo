"""Project state, versioned artifacts, approvals and revisions.

Every function takes a connection where Row Level Security applies as the signed-in
creator, so a project id from another account simply isn't found.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from curo import clock
from curo.agentic import grounding
from curo.agentic.errors import WorkflowError, not_found
from curo.agentic.schemas import PAYLOADS
from curo.agentic.stages import (
    DEPENDS_ON,
    GATE,
    KINDS,
    MAX_AGENT_REVISIONS,
    MUST_BE_APPROVED,
    OWNER,
    STAGES,
    WRITABLE_IN,
    dependents,
    stage_for_revision,
    stage_index,
)

LIVE = ("draft", "approved")


# ------------------------------------------------------------------ helpers
def log(conn: psycopg.Connection, project_id: UUID | str, actor: str, event: str, **detail) -> None:
    conn.execute(
        "insert into public.agentic_events (project_id, actor, event, detail) values (%s, %s, %s, %s)",
        (project_id, actor, event, Jsonb(detail)),
    )


def _touch(conn: psycopg.Connection, project_id, **fields) -> None:
    sets = ", ".join(f"{k} = %({k})s" for k in fields)
    conn.execute(
        f"update public.agentic_projects set {sets}{', ' if sets else ''}updated_at = %(now)s "
        "where id = %(id)s",
        {**fields, "now": clock.now(), "id": project_id},
    )


def get_project(conn: psycopg.Connection, project_id: UUID | str) -> dict:
    try:
        UUID(str(project_id))
    except ValueError:
        raise not_found("Project") from None
    row = conn.execute(
        "select * from public.agentic_projects where id = %s", (project_id,)
    ).fetchone()
    if row is None:
        raise not_found("Project")
    return row


def _writable(project: dict) -> None:
    if project["status"] == "cancelled":
        raise WorkflowError(409, "cancelled", "This project was cancelled")
    if project["status"] == "blocked":
        raise WorkflowError(
            409, "blocked", f"This project is paused for the creator: {project['blocked_reason']}"
        )


def latest(conn, project_id, kind: str, statuses: tuple[str, ...] = LIVE) -> dict | None:
    return conn.execute(
        """select * from public.agentic_artifacts
            where project_id = %s and kind = %s and status = any(%s)
            order by version desc limit 1""",
        (project_id, kind, list(statuses)),
    ).fetchone()


def current(conn, project_id, kind: str, approved_only: bool) -> dict | None:
    """The version that work downstream should be built on."""
    return latest(conn, project_id, kind, ("approved",) if approved_only else LIVE)


def artifact(conn, project_id, artifact_id) -> dict:
    try:
        UUID(str(artifact_id))
    except ValueError:
        raise not_found("Artifact") from None
    row = conn.execute(
        "select * from public.agentic_artifacts where project_id = %s and id = %s",
        (project_id, artifact_id),
    ).fetchone()
    if row is None:
        raise not_found("Artifact")
    return row


def _inputs(conn, project_id, kind: str) -> list[dict]:
    refs = []
    for dep in DEPENDS_ON[kind]:
        need_approved = dep in MUST_BE_APPROVED.get(kind, ())
        row = current(conn, project_id, dep, approved_only=need_approved)
        if row is None:
            state = "an approved" if need_approved else "a"
            raise WorkflowError(
                409,
                "missing_input",
                f"A {kind.replace('_', ' ')} needs {state} {dep.replace('_', ' ')} first",
                missing=dep,
            )
        refs.append({"kind": dep, "artifact_id": str(row["id"]), "version": row["version"]})
    return refs


def stale_refs(conn, project_id, refs: list[dict]) -> list[dict]:
    """Refs that no longer point at the current version of their kind."""
    out = []
    for ref in refs:
        dep = ref["kind"]
        row = latest(conn, project_id, dep)
        if row is None or str(row["id"]) != ref["artifact_id"]:
            out.append({**ref, "current_version": row["version"] if row else None})
    return out


def public_artifact(row: dict | None) -> dict | None:
    if row is None:
        return None
    return {
        "id": str(row["id"]),
        "kind": row["kind"],
        "version": row["version"],
        "owner_agent": row["owner_agent"],
        "status": row["status"],
        "payload": row["payload"],
        "input_version_refs": row["input_version_refs"],
        "source_refs": row["source_refs"],
        "approval": row["approval"],
        "stale_reason": row["stale_reason"],
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
    }


# ------------------------------------------------------------------ projects
def create_project(conn: psycopg.Connection, creator_id, title: str) -> dict:
    row = conn.execute(
        """insert into public.agentic_projects (creator_id, title, created_at, updated_at)
           values (%s, %s, %s, %s) returning *""",
        (creator_id, title.strip()[:120] or "Untitled reel", clock.now(), clock.now()),
    ).fetchone()
    log(conn, row["id"], "creator", "project_created", title=row["title"])
    return row


def list_projects(conn: psycopg.Connection) -> list[dict]:
    return conn.execute(
        "select * from public.agentic_projects order by created_at desc limit 50"
    ).fetchall()


def state(conn: psycopg.Connection, project_id) -> dict:
    """Everything the agents and the UI need to know about where a project stands."""
    p = get_project(conn, project_id)
    artifacts = {}
    for kind in KINDS:
        row = latest(conn, p["id"], kind, ("draft", "approved", "stale", "rejected"))
        approved = current(conn, p["id"], kind, approved_only=True)
        artifacts[kind] = {
            "latest": public_artifact(row),
            "approved_version": approved["version"] if approved else None,
        }
    takes = conn.execute(
        """select id, take_no, status, duration_s, created_at from public.agentic_takes
            where project_id = %s and status <> 'deleted' order by take_no""",
        (p["id"],),
    ).fetchall()
    writable = [k for k in KINDS if p["stage"] in WRITABLE_IN[k]]
    awaiting = [
        k
        for k in writable
        if k in GATE and (a := artifacts[k]["latest"]) and a["status"] == "draft"
    ]
    return {
        "project": {
            "id": str(p["id"]),
            "title": p["title"],
            "stage": p["stage"],
            "status": p["status"],
            "blocked_reason": p["blocked_reason"],
            "revision_count": p["revision_count"],
            "max_agent_revisions": MAX_AGENT_REVISIONS,
            "updated_at": p["updated_at"].isoformat(),
        },
        "stages": list(STAGES),
        "writable_kinds": writable,
        "awaiting_creator_approval": awaiting,
        "artifacts": artifacts,
        "takes": [
            {
                "id": str(t["id"]),
                "take_no": t["take_no"],
                "status": t["status"],
                "duration_s": float(t["duration_s"]) if t["duration_s"] is not None else None,
            }
            for t in takes
        ],
    }


# ------------------------------------------------------------------ artifacts
def submit(
    conn: psycopg.Connection,
    project_id,
    kind: str,
    payload: dict[str, Any],
    actor: str | None = None,
) -> dict:
    """Save a new draft version. The server fills input refs and measured fields itself."""
    if kind not in KINDS:
        raise WorkflowError(422, "bad_kind", f"Unknown artifact kind {kind!r}")
    p = get_project(conn, project_id)
    _writable(p)
    if p["stage"] not in WRITABLE_IN[kind]:
        raise WorkflowError(
            409,
            "wrong_stage",
            f"A {kind.replace('_', ' ')} can't be saved while the project is at {p['stage']}",
            stage=p["stage"],
        )
    try:
        model = PAYLOADS[kind].model_validate(payload)
    except ValidationError as exc:
        raise WorkflowError(
            422,
            "invalid_payload",
            f"The {kind.replace('_', ' ')} doesn't match its schema",
            errors=[
                {"loc": ".".join(str(x) for x in e["loc"]), "msg": e["msg"]} for e in exc.errors()
            ][:20],
        ) from None
    refs = _inputs(conn, p["id"], kind)
    body, sources = grounding.check_and_enrich(conn, p, kind, model.model_dump(), refs)
    now = clock.now()
    conn.execute(
        """update public.agentic_artifacts set status = 'superseded', updated_at = %s
            where project_id = %s and kind = %s and status = 'draft'""",
        (now, p["id"], kind),
    )
    version = conn.execute(
        "select coalesce(max(version), 0) + 1 as v from public.agentic_artifacts "
        "where project_id = %s and kind = %s",
        (p["id"], kind),
    ).fetchone()["v"]
    row = conn.execute(
        """insert into public.agentic_artifacts
             (project_id, kind, version, owner_agent, payload, input_version_refs, source_refs,
              created_at, updated_at)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning *""",
        (p["id"], kind, version, OWNER[kind], Jsonb(body), Jsonb(refs), Jsonb(sources), now, now),
    ).fetchone()
    # Drafts built on an earlier version of this kind are out of date now.
    downstream = conn.execute(
        """select id from public.agentic_artifacts
            where project_id = %s and kind = any(%s) and status = 'draft'""",
        (p["id"], dependents(kind)),
    ).fetchall()
    _mark_stale(
        conn,
        [r["id"] for r in downstream],
        f"a newer {kind.replace('_', ' ')} (v{version}) replaced the one it was built on",
    )
    log(
        conn,
        p["id"],
        actor or OWNER[kind],
        "artifact_saved",
        kind=kind,
        version=version,
        made_stale=len(downstream),
    )
    _touch(conn, p["id"])
    return row


def approve(
    conn: psycopg.Connection,
    project_id,
    artifact_id,
    selection: dict | None = None,
    note: str | None = None,
    override: bool = False,
) -> dict:
    """The creator's approval: the only way a project passes a gate."""
    p = get_project(conn, project_id)
    _writable(p)
    a = artifact(conn, p["id"], artifact_id)
    kind = a["kind"]
    if a["status"] != "draft":
        raise WorkflowError(
            409, "not_draft", f"Only a draft can be approved (this is {a['status']})"
        )
    if p["stage"] not in WRITABLE_IN[kind]:
        raise WorkflowError(409, "wrong_stage", f"The project has moved on from {kind}")
    stale = stale_refs(conn, p["id"], a["input_version_refs"])
    if stale:  # a backstop: submit() already marks drafts stale when their inputs change
        raise WorkflowError(
            409,
            "stale_input",
            "This draft was built on an older version; ask its agent to redo it",
            stale=stale,
        )
    approval: dict[str, Any] = {"by": "creator", "at": clock.now().isoformat()}
    if note:
        approval["note"] = note[:500]
    if kind == "opportunity_set":
        ids = {o["id"] for o in a["payload"]["opportunities"]}
        chosen = (selection or {}).get("opportunity_id")
        if chosen not in ids:
            raise WorkflowError(422, "selection_required", "Pick one opportunity to go ahead with")
        approval["selection"] = {"opportunity_id": chosen}
    if kind == "take_review":
        approval["selection"] = {"take_id": a["payload"]["take_id"]}
    if kind == "validation_report":
        fails = [c["id"] for c in a["payload"].get("checks", []) if c["result"] == "fail"]
        if fails and not override:
            raise WorkflowError(
                409,
                "checks_failed",
                "Some checks failed; fix them or confirm you want to mark it ready anyway",
                failed=fails,
            )
        if fails:
            approval["override_failed_checks"] = fails
    now = clock.now()
    conn.execute(
        """update public.agentic_artifacts set status = 'superseded', updated_at = %s
            where project_id = %s and kind = %s and status = 'approved'""",
        (now, p["id"], kind),
    )
    row = conn.execute(
        """update public.agentic_artifacts set status = 'approved', approval = %s, updated_at = %s
            where id = %s returning *""",
        (Jsonb(approval), now, a["id"]),
    ).fetchone()
    fields: dict[str, Any] = {}
    if kind in GATE:
        fields["stage"] = GATE[kind]
        if GATE[kind] == "READY":
            fields["status"] = "ready"
    _touch(conn, p["id"], **fields)
    log(
        conn,
        p["id"],
        "creator",
        "approved",
        kind=kind,
        version=a["version"],
        stage=fields.get("stage", p["stage"]),
    )
    return row


def reject(conn: psycopg.Connection, project_id, artifact_id, note: str | None = None) -> dict:
    p = get_project(conn, project_id)
    _writable(p)
    a = artifact(conn, p["id"], artifact_id)
    if a["status"] != "draft":
        raise WorkflowError(409, "not_draft", "Only a draft can be rejected")
    row = conn.execute(
        """update public.agentic_artifacts set status = 'rejected', approval = %s, updated_at = %s
            where id = %s returning *""",
        (
            Jsonb(
                {
                    "by": "creator",
                    "at": clock.now().isoformat(),
                    "rejected": True,
                    "note": (note or "")[:500],
                }
            ),
            clock.now(),
            a["id"],
        ),
    ).fetchone()
    log(conn, p["id"], "creator", "rejected", kind=a["kind"], version=a["version"], note=note or "")
    return row


def _mark_stale(conn, ids: list, reason: str) -> None:
    if ids:
        conn.execute(
            """update public.agentic_artifacts set status = 'stale', stale_reason = %s,
                      updated_at = %s where id = any(%s)""",
            (reason, clock.now(), list(ids)),
        )


def request_revision(
    conn: psycopg.Connection, project_id, kind: str, reason: str, actor: str
) -> dict:
    """Send work back to an earlier step. Everything built on it becomes stale.

    Agents may do this a bounded number of times; past that the project pauses for the
    creator, so two agents can't loop forever.
    """
    if kind not in KINDS:
        raise WorkflowError(422, "bad_kind", f"Unknown artifact kind {kind!r}")
    p = get_project(conn, project_id)
    _writable(p)
    target = stage_for_revision(kind)
    if stage_index(target) > stage_index(p["stage"]):
        raise WorkflowError(409, "not_reached", f"The project hasn't reached {kind} yet")
    count = p["revision_count"]
    if actor != "creator":
        if count >= MAX_AGENT_REVISIONS:
            # Committed on its own: the refusal below rolls back the request's transaction.
            # The project id was just read under the creator's RLS, so it is theirs.
            from curo.db import service_connection

            with service_connection() as own:
                _touch(
                    own,
                    p["id"],
                    status="blocked",
                    blocked_reason=f"Agents asked for more than {MAX_AGENT_REVISIONS} revisions",
                )
                log(own, p["id"], "system", "blocked", reason="revision limit")
            raise WorkflowError(
                409, "revision_limit", "Too many revisions; the creator has to decide what's next"
            )
        count += 1
    downstream = dependents(kind)
    rows = conn.execute(
        """select id from public.agentic_artifacts
            where project_id = %s and kind = any(%s) and status in ('draft', 'approved')""",
        (p["id"], downstream),
    ).fetchall()
    _mark_stale(
        conn, [r["id"] for r in rows], f"{kind.replace('_', ' ')} is being revised: {reason[:200]}"
    )
    if kind in ("script", "idea", "opportunity_set", "creator_profile", "trend_report"):
        conn.execute(
            "update public.agentic_takes set status = 'stale' where project_id = %s and status = 'analysed'",
            (p["id"],),
        )
    # A draft of the revised kind that hasn't been approved is superseded by the redo.
    conn.execute(
        """update public.agentic_artifacts set status = 'stale', stale_reason = %s, updated_at = %s
            where project_id = %s and kind = %s and status = 'draft'""",
        (f"revision requested: {reason[:200]}", clock.now(), p["id"], kind),
    )
    status = "active" if p["status"] == "ready" else p["status"]
    _touch(conn, p["id"], stage=target, revision_count=count, status=status)
    log(
        conn,
        p["id"],
        actor,
        "revision_requested",
        kind=kind,
        reason=reason[:500],
        stage=target,
        stale=len(rows),
    )
    return state(conn, p["id"])


def resume(conn: psycopg.Connection, project_id) -> dict:
    """The creator unblocks a paused project (resetting the agents' revision budget)."""
    p = get_project(conn, project_id)
    if p["status"] != "blocked":
        raise WorkflowError(409, "not_blocked", "This project isn't paused")
    _touch(conn, p["id"], status="active", blocked_reason=None, revision_count=0)
    log(conn, p["id"], "creator", "resumed")
    return state(conn, p["id"])


def cancel(conn: psycopg.Connection, project_id) -> dict:
    p = get_project(conn, project_id)
    _touch(conn, p["id"], status="cancelled")
    log(conn, p["id"], "creator", "cancelled")
    return state(conn, p["id"])


def events(conn: psycopg.Connection, project_id, after: int = 0) -> list[dict]:
    p = get_project(conn, project_id)
    rows = conn.execute(
        """select id, actor, event, detail, created_at from public.agentic_events
            where project_id = %s and id > %s order by id limit 500""",
        (p["id"], after),
    ).fetchall()
    return [{**r, "created_at": r["created_at"].isoformat()} for r in rows]


def begin_recording(conn: psycopg.Connection, project: dict) -> None:
    if project["stage"] == "STORYBOARD_APPROVED":
        _touch(conn, project["id"], stage="RECORDING")
        log(conn, project["id"], "creator", "recording_started")
    elif project["stage"] != "RECORDING":
        raise WorkflowError(409, "wrong_stage", "Approve the storyboard before recording takes")
