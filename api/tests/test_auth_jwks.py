"""Supabase projects on asymmetric signing keys: ES256 tokens are checked against the JWKS."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException

from curo import auth


def _claims(uid):
    now = datetime.now(UTC)
    return {
        "sub": str(uid),
        "aud": "authenticated",
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }


def test_es256_tokens_verify_against_the_project_keys_and_forgeries_fail(monkeypatch):
    good = ec.generate_private_key(ec.SECP256R1())
    other = ec.generate_private_key(ec.SECP256R1())
    keys = {"k1": good.public_key()}
    monkeypatch.setattr(
        auth,
        "_jwks",
        lambda: SimpleNamespace(
            get_signing_key_from_jwt=lambda t: SimpleNamespace(
                key=keys[jwt.get_unverified_header(t)["kid"]]
            )
        ),
    )
    uid = uuid4()
    token = jwt.encode(_claims(uid), good, algorithm="ES256", headers={"kid": "k1"})
    assert auth.verify_token(token).id == uid
    forged = jwt.encode(_claims(uid), other, algorithm="ES256", headers={"kid": "k1"})
    with pytest.raises(HTTPException) as e:
        auth.verify_token(forged)
    assert e.value.status_code == 401


def test_hs256_still_works_and_unsigned_tokens_are_refused():
    uid = uuid4()
    token, _ = auth.issue_token(uid, "a@b.co")
    assert auth.verify_token(token).id == uid
    unsigned = jwt.encode(_claims(uid), None, algorithm="none")
    with pytest.raises(HTTPException):
        auth.verify_token(unsigned)


def test_production_with_supabase_signing_keys_needs_no_jwt_secret(monkeypatch):
    from curo.config import DEV_JWT_SECRET, Settings

    monkeypatch.delenv("SUPABASE_JWT_SECRET", raising=False)
    s = Settings(
        _env_file=None,
        app_env="production",
        auth_provider="supabase",
        supabase_url="https://abc.supabase.co",
        supabase_jwt_secret="",
    )
    assert s.supabase_jwt_secret and s.supabase_jwt_secret != DEV_JWT_SECRET
    with pytest.raises(ValueError, match="SUPABASE_JWT_SECRET"):
        Settings(
            _env_file=None, app_env="production", auth_provider="local", supabase_jwt_secret=""
        )


def test_a_token_issued_a_few_seconds_ahead_of_our_clock_still_verifies(monkeypatch):
    # Supabase's clock can run slightly ahead of ours; PyJWT rejects a future iat by default.
    key = ec.generate_private_key(ec.SECP256R1())
    monkeypatch.setattr(
        auth,
        "_jwks",
        lambda: SimpleNamespace(
            get_signing_key_from_jwt=lambda t: SimpleNamespace(key=key.public_key())
        ),
    )
    uid = uuid4()
    claims = _claims(uid) | {"iat": int((datetime.now(UTC) + timedelta(seconds=5)).timestamp())}
    token = jwt.encode(claims, key, algorithm="ES256", headers={"kid": "k1"})
    assert auth.verify_token(token).id == uid


def test_a_rejected_token_logs_why_without_the_token(monkeypatch, caplog):
    token = jwt.encode(_claims(uuid4()), "not-the-secret" * 4, algorithm="HS256")
    with caplog.at_level("WARNING", logger="curo.auth"), pytest.raises(HTTPException):
        auth.verify_token(token)
    assert "alg=HS256" in caplog.text
    assert token not in caplog.text


def test_a_key_in_supabase_url_is_named_as_a_mistake_but_never_printed(monkeypatch, caplog):
    from curo.config import get_settings

    monkeypatch.setattr(get_settings(), "supabase_url", "https://sb_secret_abcdefghijklmnop")
    monkeypatch.setattr(auth, "_jwks_client", None)
    key = ec.generate_private_key(ec.SECP256R1())
    token = jwt.encode(_claims(uuid4()), key, algorithm="ES256", headers={"kid": "k1"})
    monkeypatch.setattr(
        jwt.PyJWKClient,
        "get_signing_key_from_jwt",
        lambda self, t: (_ for _ in ()).throw(jwt.PyJWKClientConnectionError("no such host")),
    )
    with caplog.at_level("WARNING", logger="curo.auth"), pytest.raises(HTTPException):
        auth.verify_token(token)
    assert "looks like a key" in caplog.text
    assert "sb_secret_abcdefghijklmnop" not in caplog.text
