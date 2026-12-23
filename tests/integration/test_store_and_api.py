import os
from dataclasses import replace
from unittest.mock import MagicMock
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from plumbline.domain.chunking import Chunk
from plumbline.github.reader import Head, RepoError
from plumbline.retrieval.base import Query
from plumbline.retrieval.postgres import PostgresRetriever
from plumbline.service import Reviewer
from plumbline.store import db
from plumbline.store.reports import DiskReports
from plumbline.worker import process_one
from tests.fakes import FakeEmbedder, FakeModel
from tests.helpers import repo
from tests.unit.test_checks import GOOD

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
    def __init__(self, error=None, private=False):
        self.error = error
        self.snapshot = replace(repo(GOOD), private=private)

    def head(self, name, *, allow_private=False, ref=""):
        if self.error:
            raise self.error
        return Head("owner/name", self.snapshot.private, self.snapshot.commits)

    def read_at(self, head):
        return replace(self.snapshot, commit_sha=head.sha)


@pytest.fixture
def reviewer(conn, tmp_path):
    def make(reader=None, model=None, langfuse=None):
        retriever = PostgresRetriever(conn, FakeEmbedder())
        retriever.index_guides()
        reports = DiskReports(str(tmp_path))
        return Reviewer(
            conn, reader or FakeReader(), retriever, model or FakeModel(), reports, 1.0, langfuse
        )

    return make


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
def test_worker_errors_are_safe_to_show(conn, reviewer, error, shown):
    run_id = db.enqueue(conn, "o/a")
    assert process_one(conn, lambda: reviewer(FakeReader(error)))
    run = db.get_run(conn, run_id)
    assert run["status"] == "failed"
    assert run["error"].startswith(shown)


def test_api_from_request_to_result(conn, url, reviewer, tmp_path, monkeypatch):
    monkeypatch.setenv("PLUMBLINE_REPORTS_DIR", str(tmp_path))
    monkeypatch.setenv("PLUMBLINE_DATABASE_URL", url)
    from plumbline.web.app import app

    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.post("/api/runs", json={"repo": "https://evil.com/a/b"}).status_code == 422
        run_id = client.post("/api/runs", json={"repo": "https://github.com/o/r"}).json()["id"]
        assert client.get(f"/api/runs/{run_id}").json()["status"] == "queued"
        assert client.get(f"/api/runs/{run_id}/report.md").status_code == 404
        assert process_one(conn, reviewer)
        done = client.get(f"/api/runs/{run_id}").json()
        assert done["status"] == "done"
        assert len(done["checks"]) == 20
        assert done["findings"][0]["evidence"]["quote"]
        report = client.get(f"/api/runs/{run_id}/report.md").text
        assert report.startswith("# Readiness report: owner/name")


def test_unchanged_commit_is_answered_for_free(conn, reviewer):
    model = FakeModel()
    ids = [db.start(conn, "Owner/Name") for _ in range(2)]
    for run_id in ids:
        assert reviewer(model=model).run(run_id, "Owner/Name")
    assert len(model.calls) == 6
    first, second = (db.get_run(conn, i) for i in ids)
    assert first["cost_usd"] > 0
    assert second["cost_usd"] == 0
    for key in ("score", "scores", "findings", "report", "summary"):
        assert first[key] == second[key]


def test_private_run_is_hidden_and_its_code_is_not_kept(conn, reviewer):
    run_id = db.start(conn, "owner/name")
    assert reviewer(FakeReader(private=True)).run(run_id, "owner/name", allow_private=True)
    assert db.get_run(conn, run_id) is None
    left = conn.execute("SELECT count(*) AS n FROM chunks WHERE run_id = %s", (run_id,))
    assert left.fetchone()["n"] == 0


def test_search_finds_by_meaning_and_by_word_and_stays_in_its_run(conn):
    retriever = PostgresRetriever(conn, FakeEmbedder())
    mine, other = db.start(conn, "o/a"), db.start(conn, "o/b")
    chunks = [
        Chunk("docs/pay.md", 1, "refund payment rules"),
        Chunk("docs/log.md", 1, "logging levels"),
        Chunk("src/pay.py", 1, "refund payment code"),
    ]
    retriever.index(mine, chunks)
    retriever.index(other, [Chunk("docs/x.md", 1, "refund payment rules elsewhere")])
    found = retriever.search(mine, [Query("refund payment", "^docs/", 1)])
    assert [c.path for c in found] == ["docs/pay.md"]
    assert retriever.search(uuid4(), [Query("refund payment")]) == []
    assert retriever.search(mine, [Query("'\"; & | ! :* (")]) is not None


def test_common_words_do_not_decide_a_search(conn):
    retriever = PostgresRetriever(conn, FakeEmbedder())
    run_id = db.start(conn, "o/a")
    filler = "how the and what is to a of in it for on with this that " * 5
    retriever.index(run_id, [Chunk("ad.md", 1, filler), Chunk("keys.md", 1, "restore keys")])
    found = retriever.ranked_files(run_id, Query("how is it that the keys restore", limit=1))
    assert found == ["keys.md"]
    assert retriever.search(run_id, [Query("how is the")])  # only common words still works


def test_guides_are_loaded_once(conn):
    retriever = PostgresRetriever(conn, FakeEmbedder())
    assert retriever.index_guides()
    assert not retriever.index_guides()
    assert "deploy-safety.md" in {c.path for c in retriever.guides("rollback deploy script", 3)}


def test_public_reviews_are_traced_and_private_ones_never(conn, reviewer):
    client = MagicMock()
    run_id = db.start(conn, "owner/name")
    assert reviewer(FakeReader(private=True), langfuse=client).run(
        run_id, "owner/name", allow_private=True
    )
    assert client.mock_calls == []
    assert reviewer(langfuse=client).run(db.start(conn, "owner/name"), "owner/other")
    client.start_observation.assert_not_called()  # answered with the saved review
    conn.execute("DELETE FROM runs")
    assert reviewer(langfuse=client).run(db.start(conn, "owner/name"), "owner/name")
    client.start_observation.assert_called_once()
