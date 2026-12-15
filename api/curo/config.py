"""Settings, read from the environment (see .env.example at the repo root).

This is the only module that knows about MOCK_MODE. Business logic asks
``settings.provider("llm")`` and never branches on mock mode itself.
"""

from __future__ import annotations

import os
import re
import secrets
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import PrivateAttr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


def tidy_supabase_url(url: str) -> str:
    """Accept the project URL as people paste it: without https://, in quotes, or with a
    trailing /rest/v1 or slash copied from the dashboard."""
    url = url.strip().strip("'\"").strip()
    if not url:
        return url
    if "://" not in url:
        # A bare project ref (the id in the dashboard's URL) stands for its .supabase.co host.
        if re.fullmatch(r"[a-z0-9]{15,40}", url):
            url = f"https://{url}.supabase.co"
        else:
            url = "https://" + url
    url = url.rstrip("/")
    for suffix in ("/rest/v1", "/auth/v1", "/storage/v1"):
        if url.endswith(suffix):
            url = url[: -len(suffix)]
    return url


def tidy_redis_url(url: str) -> str:
    """Accept the forms Upstash shows for its Redis address.

    Its "redis-cli --tls -u redis://default:...@host:6379" command is reduced to the
    URL, and --tls turns redis:// into rediss://. Quotes and spaces are dropped.
    Anything else comes back unchanged, so a wrong value still fails loudly.
    """
    import shlex

    url = url.strip().strip("'\"")
    if url.startswith("redis-cli"):
        try:
            words = shlex.split(url)
        except ValueError:
            words = url.split()
        tls = "--tls" in words
        found = next((w for w in words if w.startswith(("redis://", "rediss://"))), "")
        if found:
            url = found
            if tls and url.startswith("redis://"):
                url = "rediss://" + url[len("redis://") :]
    return url


def tidy_database_url(url: str) -> str:
    """Repair a pasted Postgres URL whose password breaks URL parsing.

    Supabase shows its connection string as ...:[YOUR-PASSWORD]@host, and people
    often keep the square brackets, or have @ # / : ? in the password. Both make the
    driver read part of the password as the host. Here the user and password are
    taken up to the LAST @, a [ ] pair around the whole password is dropped, and
    both are percent-encoded. A URL that already parses cleanly comes back unchanged.
    """
    from urllib.parse import quote, unquote

    url = url.strip()
    scheme, sep, rest = url.partition("://")
    if not sep or "@" not in rest:
        return url
    userinfo, _, hostpart = rest.rpartition("@")
    user, colon, password = userinfo.partition(":")
    if password.startswith("[") and password.endswith("]") and len(password) > 2:
        password = password[1:-1]
    # unquote first so an already-encoded password is not encoded twice
    user_q = quote(unquote(user), safe="")
    pw_q = quote(unquote(password), safe="")
    return f"{scheme}://{user_q}{':' + pw_q if colon else ''}@{hostpart}"


# CURO_ENV_FILE picks a different env file; an empty value reads none (tests do this).
ENV_FILE = os.environ.get("CURO_ENV_FILE", str(REPO_ROOT / ".env")) or None

# Used only when APP_ENV=development/test and no secret is configured.
DEV_JWT_SECRET = "curo-local-dev-only-not-a-secret"

ProviderName = Literal["public_data", "video", "embedding", "llm", "storage", "monitoring", "auth"]

# What each provider resolves to when MOCK_MODE is off and no override is set.
_REAL_DEFAULTS: dict[str, str] = {
    "video": "gemini",
    "embedding": "gemini",
    "llm": "claude",
    "storage": "supabase",
    "monitoring": "live",
    "auth": "supabase",
}
# What each provider resolves to in MOCK_MODE.
_MOCK_DEFAULTS: dict[str, str] = {
    "public_data": "mock",
    "video": "mock",
    "embedding": "mock",
    "llm": "mock",
    "storage": "local",
    "monitoring": "noop",
    "auth": "local",
}


class Settings(BaseSettings):
    # Real environment variables win over the repo-root .env file.
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore", case_sensitive=False)

    # --- App ---
    mock_mode: bool = True
    app_env: Literal["development", "test", "staging", "production"] = "development"
    api_base_url: str = ""

    # --- Supabase / database ---
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    _jwt_secret_from_env: bool = PrivateAttr(default=False)
    database_url: str = "postgresql://postgres:postgres@localhost:5432/curo"
    storage_bucket_videos: str = "reel-videos"
    storage_bucket_thumbs: str = "reel-thumbs"

    # --- Queue ---
    redis_url: str = "redis://localhost:6379/0"
    # rq: Redis + the worker (Docker). inline: in the caller (tests, seed). thread: one
    # background thread in the API process (tools/local_stack.py, no Docker).
    queue_mode: Literal["rq", "inline", "thread"] = "rq"

    # --- Public data (no Instagram API) ---
    public_data_primary: Literal["apify", "brightdata"] = "apify"
    apify_token: str = ""
    apify_profile_actor_id: str = ""
    apify_reels_actor_id: str = ""
    apify_comments_actor_id: str = ""
    apify_hashtag_actor_id: str = ""
    apify_webhook_secret: str = ""
    brightdata_api_key: str = ""

    # --- Anthropic ---
    anthropic_api_key: str = ""
    claude_model_main: str = "claude-sonnet-5-5"
    claude_model_fast: str = "claude-haiku-5-5"

    # --- Google Gemini ---
    gemini_api_key: str = ""
    gemini_video_model: str = "gemini-3.6-flash"
    gemini_embedding_model: str = "gemini-embedding-2"
    embedding_dim: int = 768

    # --- Monitoring ---
    sentry_dsn_backend: str = ""
    posthog_key: str = ""

    # --- Per-provider overrides (empty = follow MOCK_MODE) ---
    public_data_provider: Literal["", "mock", "apify", "brightdata"] = ""
    video_provider: Literal["", "mock", "gemini"] = ""
    embedding_provider: Literal["", "mock", "gemini"] = ""
    llm_provider: Literal["", "mock", "claude"] = ""
    storage_provider: Literal["", "local", "supabase"] = ""
    monitoring_provider: Literal["", "noop", "live"] = ""
    auth_provider: Literal["", "local", "supabase"] = ""

    # --- Collection and product limits (PLAN_V2 §4.3, §4.5, §4.6) ---
    comment_limit: int = 100  # comments read per reel
    inactive_pause_days: int = 14  # collection pauses for creators away this long
    sim_agents: int = 1000
    sim_max_seconds: float = 90.0
    sim_agent_batch: int = 100
    free_projects: int = 2
    free_simulations: int = 2
    free_chat: int = 10
    pro_projects: int = 10
    pro_simulations: int = 10
    pro_chat: int = 100
    pro_price_usd: float = 30.0
    topup_price_usd: float = 1.5
    project_revisions: int = 10
    agent_chat_messages: int = 10
    cost_alert_usd: float = 5.0
    payment_provider: Literal["mock", "razorpay"] = "mock"
    admin_emails: str = ""  # comma-separated: who sees /admin/costs
    web_url: str = "curo-sand.vercel.app"  # printed on the recap share card
    # Follower Personas (v2.2): the model's share of a persona score (the rest is code fit).
    persona_model_weight: float = 0.5
    persona_refresh_comments: int = 150  # new comments that trigger a mid-month rebuild
    cron_secret: str = ""  # POST /v1/cron/tick needs "Authorization: Bearer <CRON_SECRET>"
    claude_model_agents: str = "claude-haiku-5-5"

    # --- Agentic Creator Studio (the eight-agent network, Cognizant Agentic Web) ---
    tavily_api_key: str = ""  # A2 trend search and A4 fact checks (free: 1,000 searches/month)
    # The site-paid model router (/v1/llm). Default: Gemini's free tier through Google's
    # OpenAI-compatible endpoint, with GEMINI_API_KEY. Any OpenAI-style router works
    # (e.g. OpenRouter with LLM_PROXY_API_KEY and an allowlist of its models).
    llm_proxy_upstream: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    llm_proxy_api_key: str = ""  # empty = GEMINI_API_KEY for Google, else OPENROUTER_API_KEY
    openrouter_api_key: str = ""
    llm_proxy_models: str = "gemini-3.5-flash-lite,gemini-3.8-flash"  # comma-separated allowlist
    # Set by the server on every request. Gemini counts its thinking inside this cap, so a
    # small cap can end a turn with nothing to show (finish_reason "length").
    llm_proxy_max_tokens: int = 8192
    llm_proxy_reasoning_effort: str = "low"  # Google upstream only; "" leaves the default
    # When Google's safety filter blocks a prompt outright (finish "content_filter", nothing
    # sent), ask this model once instead. "" turns the retry off.
    llm_proxy_fallback_model: str = "gemini-3.8-flash"
    # Send every request upstream as this model, whatever the page asked for. "" = as asked.
    llm_proxy_upstream_model: str = ""
    # Seconds to wait for the first model before trying the fallback, and for both together.
    # The web host cuts a proxied request at about two minutes, so the total stays under it.
    llm_proxy_wait_s: float = 70
    llm_proxy_total_wait_s: float = 110
    llm_proxy_busy_pause_s: float = 2  # pause before asking a busy model again
    llm_proxy_max_body_kb: int = 256
    llm_proxy_daily_requests: int = 900  # all visitors together (stays inside the free quota)
    llm_proxy_visitor_hourly: int = 120  # one visitor (by IP)
    agentic_image_model: str = ""  # A5 scene images: off by default (no free image model)
    agentic_stt_model: str = ""  # A6 transcripts (empty = GEMINI_VIDEO_MODEL)
    agentic_apify_daily: int = 15  # Apify runs a day, all creators (free plan: $5 usage/month)
    agentic_search_daily: int = 30  # Tavily searches a day (free plan: 1,000/month)
    agentic_public_origin: str = ""  # e.g. https://curo.example.com (CORS for /v1/llm, /mcp)
    storage_bucket_agentic: str = "agentic-private"  # images and takes; keep it private

    # --- Local development ---
    fake_now: datetime | None = None  # time-travel anchor, e.g. 2027-08-23T10:00:00+05:30
    local_storage_dir: str = ".data/storage"
    default_timezone: str = "Asia/Kolkata"
    apply_supabase_shim: bool | None = None  # None = apply when auth provider is local
    # A folder: every AI task saves its first few inputs there, as JSON, for
    # tools/record_contracts.py to send to the real model (e.g. .data/task-inputs).
    capture_task_inputs: str = ""

    @field_validator("fake_now", mode="before")
    @classmethod
    def _blank_is_none(cls, v):
        return None if v in ("", None) else v

    @field_validator("redis_url", mode="before")
    @classmethod
    def _tidy_redis_url(cls, v):
        return tidy_redis_url(v) if isinstance(v, str) else v

    @field_validator("supabase_url", mode="before")
    @classmethod
    def _tidy_supabase_url(cls, v):
        return tidy_supabase_url(v) if isinstance(v, str) else v

    @field_validator("database_url", mode="before")
    @classmethod
    def _tidy_database_url(cls, v):
        return tidy_database_url(v) if isinstance(v, str) else v

    @model_validator(mode="after")
    def _check(self) -> Settings:
        if self.embedding_dim != 768:
            raise ValueError("EMBEDDING_DIM must be 768: the pgvector column is fixed at 768")
        self._jwt_secret_from_env = bool(self.supabase_jwt_secret)
        if not self.supabase_jwt_secret:
            if self.app_env in ("staging", "production"):
                if self.provider("auth") != "supabase" or not self.supabase_url:
                    raise ValueError("SUPABASE_JWT_SECRET is required outside development")
                # Supabase on asymmetric signing keys: tokens are checked against the
                # project's public keys, so no shared secret is needed. A random one keeps
                # HS256 tokens (and local upload signatures) from verifying at all.
                self.supabase_jwt_secret = secrets.token_urlsafe(48)
            else:
                self.supabase_jwt_secret = DEV_JWT_SECRET
        if self.app_env == "production" and self.supabase_jwt_secret == DEV_JWT_SECRET:
            raise ValueError("Refusing to run production with the development JWT secret")
        return self

    @property
    def supabase_jwt_secret_configured(self) -> bool:
        """False when the JWT secret is a generated stand-in, not one set in the environment."""
        return self._jwt_secret_from_env

    def provider(self, name: ProviderName) -> str:
        """Resolve which implementation a provider uses."""
        override = getattr(self, f"{name}_provider")
        if override:
            return override
        if self.mock_mode:
            return _MOCK_DEFAULTS[name]
        if name == "public_data":
            return self.public_data_primary
        return _REAL_DEFAULTS[name]

    @property
    def use_supabase_shim(self) -> bool:
        if self.apply_supabase_shim is not None:
            return self.apply_supabase_shim
        return self.provider("auth") == "local"


@lru_cache
def get_settings() -> Settings:
    return Settings()
