"""Shared Redis connection (queue, clock, worker heartbeats)."""

from __future__ import annotations

import threading

import redis

from curo.config import get_settings

_client: redis.Redis | None = None
_lock = threading.Lock()


def get_redis() -> redis.Redis:
    global _client
    with _lock:
        if _client is None:
            url = get_settings().redis_url
            if not url.startswith(("redis://", "rediss://", "unix://")):
                # Say what is wrong without printing the value, which holds a password.
                hint = (
                    "it looks like Upstash's REST address; use the rediss:// one"
                    if url.startswith("http")
                    else "it should start with rediss://"
                )
                raise ValueError(f"REDIS_URL is not a Redis address: {hint}")
            _client = redis.Redis.from_url(url, socket_connect_timeout=1.0, socket_timeout=3.0)
        return _client


def set_redis(client: redis.Redis | None) -> None:
    """Replace the shared client (tests pass a fakeredis instance; None resets)."""
    global _client
    with _lock:
        _client = client
