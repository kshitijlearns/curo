"""A pasted Supabase URL with an awkward password still reaches the right host."""

from psycopg.conninfo import conninfo_to_dict

from curo.config import tidy_database_url

HOST = "aws-1-eu-west-1.pooler.supabase.com"


def _parts(url):
    d = conninfo_to_dict(tidy_database_url(url))
    return d["user"], d["password"], d["host"], d["port"], d["dbname"]


def test_kept_square_brackets_and_an_at_sign():
    url = f"postgresql://postgres.abc:[pa@ss#1/x]@{HOST}:5432/postgres"
    assert _parts(url) == ("postgres.abc", "pa@ss#1/x", HOST, "5432", "postgres")


def test_a_clean_url_is_unchanged():
    url = f"postgresql://postgres.abc:Simple123@{HOST}:5432/postgres"
    assert tidy_database_url(url) == url


def test_an_encoded_password_is_not_encoded_twice():
    url = f"postgresql://postgres.abc:pa%40ss@{HOST}:5432/postgres"
    assert _parts(url)[1] == "pa@ss"


def test_the_local_default_still_works():
    url = "postgresql://postgres:postgres@localhost:5432/curo"
    assert tidy_database_url(url) == url
    assert tidy_database_url("  " + url + "\n") == url


def test_upstash_redis_cli_command_becomes_a_tls_url():
    from curo.config import tidy_redis_url

    cmd = "redis-cli --tls -u redis://default:abc123@eu1-x.upstash.io:6379"
    assert tidy_redis_url(cmd) == "rediss://default:abc123@eu1-x.upstash.io:6379"
    assert tidy_redis_url(' "rediss://default:p@h:6379" ') == "rediss://default:p@h:6379"
    assert tidy_redis_url("https://eu1-x.upstash.io") == "https://eu1-x.upstash.io"


def test_a_bad_redis_url_does_not_break_the_clock(monkeypatch):
    from curo import clock, redis_client
    from curo.config import get_settings

    monkeypatch.setattr(get_settings(), "redis_url", "https://eu1-x.upstash.io")
    redis_client.set_redis(None)
    monkeypatch.setattr(clock, "_redis_down_until", 0.0)
    try:
        assert clock._redis() is None
    finally:
        redis_client.set_redis(None)


def test_supabase_url_without_a_scheme_or_with_a_path_is_tidied():
    from curo.config import tidy_supabase_url

    assert tidy_supabase_url("abc.supabase.co") == "https://abc.supabase.co"
    assert tidy_supabase_url(' "https://abc.supabase.co/rest/v1/" ') == "https://abc.supabase.co"
    assert tidy_supabase_url("https://abc.supabase.co") == "https://abc.supabase.co"
    assert tidy_supabase_url("http://localhost:54321") == "http://localhost:54321"
    assert tidy_supabase_url("") == ""


def test_a_bare_supabase_project_ref_becomes_its_url():
    from curo.config import tidy_supabase_url

    assert tidy_supabase_url("abcdefghijklmnopqrst") == "https://abcdefghijklmnopqrst.supabase.co"
