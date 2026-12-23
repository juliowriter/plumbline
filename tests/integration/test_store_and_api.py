import os

import psycopg
import pytest
from fastapi.testclient import TestClient

from plumbline.github.reader import RepoError
from plumbline.store import db
from plumbline.worker import process_one
from tests.helpers import repo

URL = os.environ.get("PLUMBLINE_TEST_DATABASE_URL", "")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="PLUMBLINE_TEST_DATABASE_URL is not set"),
]
NAME = "plumbline_test"


@pytest.fixture
def url():
    """A throwaway database, so tests never touch real runs."""
    with psycopg.connect(URL, autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {NAME} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {NAME}")
        yield psycopg.conninfo.make_conninfo(URL, dbname=NAME)
        admin.execute(f"DROP DATABASE {NAME} WITH (FORCE)")


@pytest.fixture
def conn(url):
    with db.connect(url) as connection:
        db.migrate(connection)
        yield connection


class FakeReader:
    def __init__(self, error=None):
        self.error = error

    def read(self, name):
        if self.error:
            raise self.error
        return repo({"README.md": f"# {name}"})


def test_migrations_run_once(conn):
    assert db.migrate(conn) == []


def test_two_workers_never_take_the_same_run(conn, url):
    first, second = db.enqueue(conn, "o/a"), db.enqueue(conn, "o/b")
    with db.connect(url) as other:
        assert [db.claim(conn)["id"], db.claim(other)["id"]] == [first, second]
        assert db.claim(other) is None


def test_abandoned_run_is_retried_then_given_up(conn):
    run_id = db.enqueue(conn, "o/a")
    for attempt in (1, 2, 3):
        assert db.claim(conn)["attempts"] == attempt
        conn.execute("UPDATE runs SET started_at = now() - interval '1 hour'")
    assert db.claim(conn) is None
    assert db.get_run(conn, run_id)["status"] == "failed"


@pytest.mark.parametrize(
    ("error", "shown"),
    [
        (RepoError("Only public repositories can be reviewed"), "Only public"),
        (RuntimeError("internal detail"), "Something went wrong"),
    ],
)
def test_worker_errors_are_safe_to_show(conn, error, shown):
    run_id = db.enqueue(conn, "o/a")
    assert process_one(conn, FakeReader(error))
    run = db.get_run(conn, run_id)
    assert run["status"] == "failed"
    assert run["error"].startswith(shown)


def test_api_from_request_to_result(conn, url, monkeypatch):
    monkeypatch.setenv("PLUMBLINE_DATABASE_URL", url)
    from plumbline.web.app import app

    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.post("/api/runs", json={"repo": "https://evil.com/a/b"}).status_code == 422
        run_id = client.post("/api/runs", json={"repo": "https://github.com/o/r"}).json()["id"]
        assert client.get(f"/api/runs/{run_id}").json()["status"] == "queued"
        assert process_one(conn, FakeReader())
        done = client.get(f"/api/runs/{run_id}").json()
        assert done["status"] == "done"
        assert len(done["checks"]) == 20
