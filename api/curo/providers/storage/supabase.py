"""Supabase Storage (free plan: 1 GB), through its REST API with the project's secret key
(SUPABASE_SERVICE_ROLE_KEY: a new sb_secret_ key or the legacy service_role key).

The key stays on the server. Buckets are created private on first use. Signed uploads point
at Supabase itself, so the app sends the file straight there, never through CURO's API.

Endpoints (the same ones supabase-js calls):
  POST   /storage/v1/bucket                                 create a bucket
  POST   /storage/v1/object/{bucket}/{path}  (x-upsert)     store
  GET    /storage/v1/object/authenticated/{bucket}/{path}   read a private object
  HEAD   /storage/v1/object/{bucket}/{path}                 exists
  DELETE /storage/v1/object/{bucket}  {"prefixes": [...]}   delete
  POST   /storage/v1/object/list/{bucket}                   list a folder (folders have no id)
  POST   /storage/v1/object/upload/sign/{bucket}/{path}     signed upload URL
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import httpx

from curo import clock

from .base import SignedUpload, StorageError, StorageProvider, StoredObject

_TIMEOUT = httpx.Timeout(60.0, connect=10.0)


def _path(path: str) -> str:
    if not path or path.startswith("/") or ".." in path.split("/"):
        raise StorageError(f"bad storage path: {path!r}")
    return quote(path, safe="/")


def _when(text: str | None) -> datetime:
    if not text:
        return clock.now()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return clock.now()


def _auth_headers(key: str) -> dict[str, str]:
    """A new-style secret key (sb_secret_...) goes in ``apikey`` only, as Supabase asks; a
    legacy service_role key is a JWT and also goes in ``Authorization``."""
    if key.startswith("eyJ"):
        return {"apikey": key, "Authorization": f"Bearer {key}"}
    return {"apikey": key}


class SupabaseStorage(StorageProvider):
    name = "supabase"

    def __init__(
        self, url: str, service_role_key: str, transport: httpx.BaseTransport | None = None
    ):
        if not url or not service_role_key:
            raise StorageError("Supabase storage needs SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
        self.url = url.rstrip("/")
        self.key = service_role_key
        self._client = httpx.Client(
            base_url=f"{self.url}/storage/v1",
            headers=_auth_headers(service_role_key),
            timeout=_TIMEOUT,
            transport=transport,
        )
        self._ready: set[str] = set()

    def _check(self, r: httpx.Response, what: str) -> httpx.Response:
        if r.status_code >= 400:
            raise StorageError(f"Supabase storage {what} failed ({r.status_code}): {r.text[:200]}")
        return r

    def _ensure_bucket(self, bucket: str) -> None:
        if bucket in self._ready:
            return
        r = self._client.post("/bucket", json={"id": bucket, "name": bucket, "public": False})
        # 200 = made now; an existing bucket answers 400/409 "already exists"
        if r.status_code >= 400 and "exist" not in r.text.lower():
            self._check(r, f"create bucket {bucket}")
        self._ready.add(bucket)

    def put(self, bucket: str, path: str, data: bytes, content_type: str) -> str:
        self._ensure_bucket(bucket)
        r = self._client.post(
            f"/object/{bucket}/{_path(path)}",
            content=data,
            headers={"content-type": content_type, "x-upsert": "true"},
        )
        self._check(r, f"put {bucket}/{path}")
        return path

    def get(self, bucket: str, path: str) -> bytes:
        r = self._client.get(f"/object/authenticated/{bucket}/{_path(path)}")
        if r.status_code in (400, 404) and not self.exists(bucket, path):
            raise StorageError(f"not found: {bucket}/{path}")
        return self._check(r, f"get {bucket}/{path}").content

    def delete(self, bucket: str, path: str) -> None:
        r = self._client.request("DELETE", f"/object/{bucket}", json={"prefixes": [path]})
        if r.status_code not in (400, 404):  # a missing object or bucket is not an error
            self._check(r, f"delete {bucket}/{path}")

    def exists(self, bucket: str, path: str) -> bool:
        r = self._client.head(f"/object/{bucket}/{_path(path)}")
        if r.status_code < 300:
            return True
        if r.status_code in (400, 404):
            return False
        self._check(r, f"check {bucket}/{path}")
        return False

    def list(self, bucket: str, prefix: str) -> list[StoredObject]:
        folder, _, start = prefix.rpartition("/")
        out: list[StoredObject] = []
        self._walk(bucket, folder, out)
        full = f"{folder}/{start}" if folder else start
        return sorted((o for o in out if o.path.startswith(full)), key=lambda o: o.path)

    def _walk(self, bucket: str, folder: str, out: list[StoredObject]) -> None:
        offset = 0
        while True:
            r = self._client.post(
                f"/object/list/{bucket}",
                json={
                    "prefix": folder,
                    "limit": 1000,
                    "offset": offset,
                    "sortBy": {"column": "name", "order": "asc"},
                },
            )
            if r.status_code in (400, 404):  # no such bucket yet: nothing stored
                return
            entries = self._check(r, f"list {bucket}/{folder}").json()
            for e in entries:
                name = f"{folder}/{e['name']}" if folder else e["name"]
                if e.get("id") is None:
                    self._walk(bucket, name, out)
                else:
                    out.append(StoredObject(name, _when(e.get("created_at"))))
            if len(entries) < 1000:
                return
            offset += 1000

    def signed_upload(
        self, bucket: str, path: str, content_type: str, expires_in_s: int = 900
    ) -> SignedUpload:
        self._ensure_bucket(bucket)
        r = self._client.post(f"/object/upload/sign/{bucket}/{_path(path)}", json={})
        rel = self._check(r, f"sign {bucket}/{path}").json().get("url", "")
        if not rel.startswith("/"):
            raise StorageError("Supabase storage returned no upload URL")
        # Supabase keeps signed upload URLs valid for two hours; we promise no more than that.
        return SignedUpload(
            url=f"{self.url}/storage/v1{rel}",
            expires_at=clock.now() + timedelta(seconds=min(expires_in_s, 7200)),
            method="PUT",
            headers={"content-type": content_type, "x-upsert": "true"},
        )
