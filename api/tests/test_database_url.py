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
