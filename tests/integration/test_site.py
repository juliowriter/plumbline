"""The public page, its limits and the message queue, with a real database."""

import io
from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from plumbline.domain import progress
from plumbline.store import db, intake
from plumbline.store.queue import SqsQueue
from plumbline.store.reports import S3Reports
from plumbline.worker import process_one
from tests.integration.test_store_and_api import (  # noqa: F401
    FakeReader,
    conn,
    pytestmark,
    reviewer,
    url,
)

LIMITS = intake.DailyLimits(
    reviews_per_visitor=2, requests_per_visitor=4, usd=2, usd_per_review=0.5
)


@pytest.fixture
def client(conn, url, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("PLUMBLINE_REPORTS_DIR", str(tmp_path))
    monkeypatch.setenv("PLUMBLINE_DATABASE_URL", url)
    from plumbline.web.app import app

    with TestClient(app, follow_redirects=False) as c:
        yield c


def finish(conn, run_id, cost):  # noqa: F811
    conn.execute(
        "UPDATE runs SET status = 'done', cost_usd = %s, finished_at = now() WHERE id = %s",
        (cost, run_id),
    )


def test_visitor_hash_is_daily_and_covers_an_ipv6_network():
    day = date(2026, 1, 1)
    one = intake.visitor_id("2001:db8::1", "s", day)
    assert one == intake.visitor_id("2001:db8::ffff", "s", day)
    assert one != intake.visitor_id("2001:db8:0:1::1", "s", day)
    assert one != intake.visitor_id("2001:db8::1", "s", date(2026, 1, 2))
    assert one != intake.visitor_id("2001:db8::1", "other", day)


def test_visitor_limit_ignores_saved_reports(conn):  # noqa: F811
    first, new = intake.request_review(conn, "o/a", "v", LIMITS)
    assert new
    assert intake.request_review(conn, "O/A", "w", LIMITS) == (first, False)  # joins the open run
    finish(conn, first, 0)
    for name in ("o/b", "o/c"):
        finish(conn, intake.request_review(conn, name, "v", LIMITS)[0], 0.1)
    with pytest.raises(intake.Refused, match="2 reviews"):
        intake.request_review(conn, "o/d", "v", LIMITS)
    assert intake.request_review(conn, "o/d", "someone else", LIMITS)[1]


def test_a_typing_error_does_not_use_up_a_review(conn):  # noqa: F811
    for name in ("o/typo1", "o/typo2", "o/typo3"):
        db.fail(conn, intake.request_review(conn, name, "v", LIMITS)[0], "Repository not found")
    assert intake.request_review(conn, "o/real", "v", LIMITS)[1]


def test_free_requests_have_a_limit_too(conn):  # noqa: F811
    for i in range(4):
        finish(conn, intake.request_review(conn, f"o/{i}", "v", LIMITS)[0], 0)
    with pytest.raises(intake.Refused, match="Too many"):
        intake.request_review(conn, "o/x", "v", LIMITS)


def test_daily_budget_counts_open_runs_and_resets(conn):  # noqa: F811
    finish(conn, intake.request_review(conn, "o/a", "a", LIMITS)[0], 0.6)
    intake.request_review(conn, "o/b", "b", LIMITS)
    intake.request_review(conn, "o/c", "c", LIMITS)  # 0.6 spent and two open: 1.6 of 2.0
    with pytest.raises(intake.Refused, match="budget"):
        intake.request_review(conn, "o/d", "d", LIMITS)
    conn.execute("UPDATE runs SET created_at = created_at - interval '1 day', status = 'done'")
    assert intake.request_review(conn, "o/d", "d", LIMITS)[1]


def test_page_from_form_to_report(client, conn, reviewer):  # noqa: F811
    home = client.get("/")
    assert home.status_code == 200
    assert "default-src 'none'" in home.headers["content-security-policy"]
    assert client.get("/static/style.css").status_code == 200
    bad = client.post("/", data={"repo": '"><script>alert(1)</script>'})
    assert bad.status_code == 422
    assert "<script>" not in bad.text
    assert client.post("/", content=b"repo=" + b"a" * 5000).status_code == 413

    sent = client.post("/", data={"repo": "https://github.com/owner/name"})
    assert sent.status_code == 303
    where = sent.headers["location"]
    assert 'http-equiv="refresh"' in client.get(where).text
    assert process_one(conn, reviewer)
    report = client.get(where).text
    assert "out of 100" in report
    assert "https://github.com/owner/name/blob/" in report
    assert "refresh" not in report
    assert client.get(f"/runs/{uuid4()}").status_code == 404
    assert client.get("/runs/nonsense").status_code == 404


def test_waiting_page_shows_finished_steps(client, conn, reviewer):  # noqa: F811
    run_id = db.enqueue(conn, "owner/name")
    where = f"/runs/{run_id}"
    assert "Waiting for another review" in client.get(where).text
    db.claim(conn)
    for step in ("read", "indexed", "checked", "tests"):
        db.advance(conn, run_id, step)
    text = client.get(where).text
    assert 'value="4"' in text
    assert "Rate the five areas (1 of 5 done)" in text
    assert text.count('class="done"') == 3
    conn.execute("UPDATE runs SET started_at = now() - interval '1 hour'")
    assert process_one(conn, reviewer)  # a retry starts from zero
    done = db.get_run(conn, run_id)["progress"]
    assert done[:3] == ["read", "indexed", "checked"]
    assert progress.finished(done) == progress.TOTAL - 1
    assert "<progress" not in client.get(where).text


def test_repository_text_cannot_add_html(client, conn, reviewer):  # noqa: F811
    run_id = db.enqueue(conn, "owner/name")
    assert process_one(conn, reviewer)
    conn.execute(
        "UPDATE runs SET summary = %(x)s, fixes = jsonb_build_array(jsonb_build_object("
        "'title', %(x)s::text, 'why', %(x)s::text, 'how', %(x)s::text)) WHERE id = %(id)s",
        {"x": "<img src=x onerror=alert(1)>", "id": run_id},
    )
    conn.execute(
        "UPDATE findings SET title = %(x)s, evidence = evidence || jsonb_build_object("
        "'path', 'a\"onmouseover=\"alert(1)', 'quote', %(x)s::text)",
        {"x": "<b>bold</b>"},
    )
    text = client.get(f"/runs/{run_id}").text
    assert "<img" not in text
    assert "<b>" not in text
    assert 'onmouseover="' not in text


def test_fourth_review_is_refused_with_the_last_report(client, conn, reviewer):  # noqa: F811
    old = db.enqueue(conn, "owner/name")
    assert process_one(conn, reviewer)
    for name in ("a", "b", "c"):
        assert client.post("/", data={"repo": f"o/{name}"}).status_code == 303
    refused = client.post("/", data={"repo": "owner/name"})
    assert refused.status_code == 429
    assert f"/runs/{old}" in refused.text
    assert client.post("/api/runs", json={"repo": "o/z"}).status_code == 429


class FakeSqs:
    def __init__(self):
        self.messages = []

    def send_message(self, QueueUrl, MessageBody):  # noqa: N803
        self.messages.append(MessageBody)

    def receive_message(self, **_):
        return {"Messages": [{"Body": b, "ReceiptHandle": b} for b in self.messages[:1]]}

    def delete_message(self, QueueUrl, ReceiptHandle):  # noqa: N803
        self.messages.remove(ReceiptHandle)


def test_message_queue(conn, reviewer):  # noqa: F811
    sqs = FakeSqs()
    queue = SqsQueue(sqs, "q")
    assert not process_one(conn, reviewer, queue)
    run_id = db.enqueue(conn, "owner/name")
    queue.send(run_id)

    def crash():
        raise RuntimeError

    with pytest.raises(RuntimeError):
        process_one(conn, crash, queue)
    assert sqs.messages  # comes back after a crash
    assert not process_one(conn, reviewer, queue)
    assert sqs.messages  # still marked as running somewhere else, so it stays
    conn.execute("UPDATE runs SET started_at = now() - interval '1 hour'")
    assert process_one(conn, reviewer, queue)
    assert not sqs.messages
    assert db.get_run(conn, run_id)["status"] == "done"

    queue.send(run_id)  # delivered twice
    assert not process_one(conn, reviewer, queue)
    assert not sqs.messages
    sqs.messages = ["not a run"]
    assert not process_one(conn, reviewer, queue)
    assert not sqs.messages


def test_reports_in_s3():
    class Fake(dict):
        def put_object(self, Bucket, Key, Body, ContentType):  # noqa: N803
            self[Key] = Body

        def get_object(self, Bucket, Key):  # noqa: N803
            return {"Body": io.BytesIO(self[Key])}

    store = S3Reports(Fake(), "b")
    assert store.load(store.save(uuid4(), "# Olá")) == "# Olá"
