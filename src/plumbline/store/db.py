"""PostgreSQL access: migrations, and runs used as a job queue."""

from importlib.resources import files
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

MAX_ATTEMPTS = 3
STALE_AFTER = "15 minutes"


def connect(url: str) -> psycopg.Connection:
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=5, autocommit=True)


def migrate(conn: psycopg.Connection) -> list[str]:
    """Apply new migrations in order. Safe to run from several processes at once."""
    applied: list[str] = []
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(72431)")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations")}
        folder = files("plumbline.store") / "migrations"
        for item in sorted(folder.iterdir(), key=lambda f: f.name):
            if item.name.endswith(".sql") and item.name not in done:
                conn.execute(item.read_text())
                conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (item.name,))
                applied.append(item.name)
    return applied


def enqueue(conn: psycopg.Connection, repo: str) -> UUID:
    return conn.execute("INSERT INTO runs (repo) VALUES (%s) RETURNING id", (repo,)).fetchone()[
        "id"
    ]


def claim(conn: psycopg.Connection) -> dict | None:
    """Take the oldest waiting run, or one whose worker died."""
    conn.execute(
        "UPDATE runs SET status = 'failed', error = 'The review kept failing', finished_at = now() "
        "WHERE status = 'running' AND attempts >= %s AND started_at < now() - %s::interval",
        (MAX_ATTEMPTS, STALE_AFTER),
    )
    return conn.execute(
        """
        UPDATE runs SET status = 'running', started_at = now(), attempts = attempts + 1
        WHERE id = (
            SELECT id FROM runs
            WHERE status = 'queued'
               OR (status = 'running' AND started_at < now() - %s::interval)
            ORDER BY created_at
            FOR UPDATE SKIP LOCKED
            LIMIT 1
        )
        RETURNING id, repo, attempts
        """,
        (STALE_AFTER,),
    ).fetchone()


def finish(conn: psycopg.Connection, run_id: UUID, commit_sha: str, checks: list[dict]) -> None:
    conn.execute(
        "UPDATE runs SET status = 'done', commit_sha = %s, checks = %s, finished_at = now() "
        "WHERE id = %s",
        (commit_sha, Jsonb(checks), run_id),
    )


def fail(conn: psycopg.Connection, run_id: UUID, error: str) -> None:
    conn.execute(
        "UPDATE runs SET status = 'failed', error = %s, finished_at = now() WHERE id = %s",
        (error, run_id),
    )


def get_run(conn: psycopg.Connection, run_id: UUID) -> dict | None:
    return conn.execute(
        "SELECT id, repo, commit_sha, status, error, checks, created_at, finished_at "
        "FROM runs WHERE id = %s",
        (run_id,),
    ).fetchone()
