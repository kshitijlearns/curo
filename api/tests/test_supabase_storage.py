"""SupabaseStorage against a stand-in for Supabase's Storage REST API (no network)."""

from __future__ import annotations

import json

import httpx
import pytest

from curo.providers.storage.base import StorageError
from curo.providers.storage.supabase import SupabaseStorage

KEY = "sb_secret_test"


class FakeSupabase:
    """Just enough of /storage/v1 to check the calls CURO makes."""

    def __init__(self) -> None:
        self.buckets: dict[str, dict] = {}
        self.objects: dict[tuple[str, str], bytes] = {}
        self.calls: list[str] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        assert req.headers["apikey"] == KEY
        assert "authorization" not in req.headers  # an sb_secret_ key is not a JWT
        path = req.url.path.removeprefix("/storage/v1")
        self.calls.append(f"{req.method} {path}")
        missing = httpx.Response(400, json={"statusCode": "404", "error": "not_found"})
        if req.method == "POST" and path == "/bucket":
            body = json.loads(req.content)
            if body["id"] in self.buckets:
                return httpx.Response(400, json={"message": "The resource already exists"})
            self.buckets[body["id"]] = body
            return httpx.Response(200, json={"name": body["id"]})
        if req.method == "POST" and path.startswith("/object/list/"):
            bucket = path.split("/")[3]
            prefix = json.loads(req.content)["prefix"]
            names, out = set(), []
            for b, p in self.objects:
                if b != bucket or not p.startswith(f"{prefix}/" if prefix else ""):
                    continue
                rest = p[len(prefix) + 1 :] if prefix else p
                head = rest.split("/")[0]
                if head in names:
                    continue
                names.add(head)
                is_file = "/" not in rest
                out.append(
                    {
                        "name": head,
                        "id": "x" if is_file else None,
                        "created_at": "2026-12-15T10:00:00Z" if is_file else None,
                    }
                )
            return httpx.Response(200, json=out)
        if req.method == "POST" and path.startswith("/object/upload/sign/"):
            obj = path.removeprefix("/object/upload/sign/")
            return httpx.Response(200, json={"url": f"/object/upload/sign/{obj}?token=t"})
        if req.method == "POST" and path.startswith("/object/"):
            bucket, obj = path.removeprefix("/object/").split("/", 1)
            if bucket not in self.buckets:
                return missing
            assert req.headers["x-upsert"] == "true"
            self.objects[(bucket, obj)] = req.content
            return httpx.Response(200, json={"Key": f"{bucket}/{obj}"})
        if req.method == "GET" and path.startswith("/object/authenticated/"):
            bucket, obj = path.removeprefix("/object/authenticated/").split("/", 1)
            data = self.objects.get((bucket, obj))
            return httpx.Response(200, content=data) if data is not None else missing
        if req.method == "HEAD":
            bucket, obj = path.removeprefix("/object/").split("/", 1)
            return httpx.Response(200 if (bucket, obj) in self.objects else 400)
        if req.method == "DELETE":
            bucket = path.removeprefix("/object/")
            for p in json.loads(req.content)["prefixes"]:
                self.objects.pop((bucket, p), None)
            return httpx.Response(200, json=[])
        return httpx.Response(500, text=f"unexpected {req.method} {path}")


def make():
    fake = FakeSupabase()
    return fake, SupabaseStorage(
        "https://abc.supabase.co/", KEY, transport=httpx.MockTransport(fake)
    )


def test_round_trip_creates_a_private_bucket_once():
    fake, s = make()
    s.put("agentic-private", "p1/takes/a.wav", b"RIFF", "audio/wav")
    s.put("agentic-private", "p1/takes/b.wav", b"RIFF2", "audio/wav")
    assert fake.buckets["agentic-private"]["public"] is False
    assert fake.calls.count("POST /bucket") == 1
    assert s.exists("agentic-private", "p1/takes/a.wav")
    assert s.get("agentic-private", "p1/takes/b.wav") == b"RIFF2"
    s.delete("agentic-private", "p1/takes/a.wav")
    s.delete("agentic-private", "p1/takes/a.wav")  # missing is fine
    assert not s.exists("agentic-private", "p1/takes/a.wav")
    with pytest.raises(StorageError, match="not found"):
        s.get("agentic-private", "p1/takes/a.wav")


def test_an_existing_bucket_is_not_an_error_and_list_walks_folders():
    fake, s = make()
    fake.buckets["v"] = {"id": "v", "public": False}
    s.put("v", "uploads/u1/x.mp4", b"1", "video/mp4")
    s.put("v", "uploads/u1/deep/y.mp4", b"2", "video/mp4")
    s.put("v", "uploads/u2/z.mp4", b"3", "video/mp4")
    assert [o.path for o in s.list("v", "uploads/u1/")] == [
        "uploads/u1/deep/y.mp4",
        "uploads/u1/x.mp4",
    ]
    assert s.list("nope", "a/") == []


def test_signed_uploads_point_at_supabase_and_paths_cannot_escape():
    _, s = make()
    up = s.signed_upload("v", "uploads/u1/x.mp4", "video/mp4")
    assert (
        up.url == "https://abc.supabase.co/storage/v1/object/upload/sign/v/uploads/u1/x.mp4?token=t"
    )
    assert up.method == "PUT" and up.headers["content-type"] == "video/mp4"
    for bad in ("../x", "/abs", "a/../../b", ""):
        with pytest.raises(StorageError):
            s.put("v", bad, b"", "text/plain")
