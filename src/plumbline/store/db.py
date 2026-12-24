"""PostgreSQL access: migrations, and runs used as a job queue."""

from importlib.resources import files
from uuid import UUID

import psycopg
from psycopg import sql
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


def start(conn: psycopg.Connection, repo: str) -> UUID:
    """A run that the caller handles itself, so no worker takes it."""
    return conn.execute(
        "INSERT INTO runs (repo, status, started_at, attempts) "
        "VALUES (%s, 'running', now(), %s) RETURNING id",
        (repo, MAX_ATTEMPTS),
    ).fetchone()["id"]


def claim(conn: psycopg.Connection, run_id: UUID | None = None) -> dict | None:
    """Take the oldest waiting run or the named one, also when its worker died."""
    conn.execute(
        "UPDATE runs SET status = 'failed', error = 'The review kept failing', finished_at = now() "
        "WHERE status = 'running' AND attempts >= %s AND started_at < now() - %s::interval",
        (MAX_ATTEMPTS, STALE_AFTER),
    )
    return conn.execute(
        """
        UPDATE runs SET status = 'running', started_at = now(), attempts = attempts + 1,
            progress = '{}'
        WHERE id = (
            SELECT id FROM runs
            WHERE (status = 'queued'
                   OR (status = 'running' AND started_at < now() - %s::interval))
              AND (%s::uuid IS NULL OR id = %s)
            ORDER BY created_at
            FOR UPDATE SKIP LOCKED
            LIMIT 1
        )
        RETURNING id, repo, attempts
        """,
        (STALE_AFTER, run_id, run_id),
    ).fetchone()


def is_open(conn: psycopg.Connection, run_id: UUID) -> bool:
    row = conn.execute(
        "SELECT 1 FROM runs WHERE id = %s AND status IN ('queued', 'running')", (run_id,)
    ).fetchone()
    return row is not None


def advance(conn: psycopg.Connection, run_id: UUID, step: str) -> None:
    """Record a finished step for the waiting page."""
    conn.execute(
        "UPDATE runs SET progress = array_append(progress, %s) WHERE id = %s", (step, run_id)
    )


def finish(conn: psycopg.Connection, run_id: UUID, values: dict, findings: list[dict]) -> None:
    """Store a finished review. `values` maps columns of `runs` to their content."""
    columns = sql.SQL(", ").join(
        sql.SQL("{} = {}").format(sql.Identifier(c), sql.Placeholder(c)) for c in values
    )
    row = {c: Jsonb(v) if isinstance(v, (dict, list)) else v for c, v in values.items()}
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            sql.SQL(
                "UPDATE runs SET status = 'done', finished_at = now(), {} WHERE id = %(run_id)s"
            ).format(columns),
            {**row, "run_id": run_id},
        )
        cur.executemany(
            "INSERT INTO findings (run_id, category, criterion, kind, title, detail, evidence) "
            "VALUES (%(run_id)s, %(category)s, %(criterion)s, %(kind)s, %(title)s, %(detail)s, "
            "%(evidence)s)",
            [{**f, "run_id": run_id, "evidence": Jsonb(f["evidence"])} for f in findings],
        )
        # Only needed while the review runs, and the code may be private
        cur.execute("DELETE FROM chunks WHERE run_id = %s", (run_id,))


def reuse(conn: psycopg.Connection, run_id: UUID, repo: str, commit_sha: str, version: str) -> bool:
    """Answer a run with the saved review of the same commit, at no cost."""
    saved = conn.execute(
        "SELECT id FROM runs WHERE status = 'done' AND lower(repo) = lower(%s) "
        "AND commit_sha = %s AND version = %s ORDER BY finished_at DESC LIMIT 1",
        (repo, commit_sha, version),
    ).fetchone()
    if saved is None:
        return False
    with conn.transaction():
        conn.execute(
            """
            UPDATE runs r SET status = 'done', finished_at = now(), cost_usd = 0, usage = '[]',
                repo = s.repo, commit_sha = s.commit_sha, version = s.version,
                private = s.private, checks = s.checks, score = s.score, scores = s.scores,
                ratings = s.ratings, summary = s.summary, fixes = s.fixes, report = s.report
            FROM runs s WHERE r.id = %s AND s.id = %s
            """,
            (run_id, saved["id"]),
        )
        conn.execute(
            "INSERT INTO findings (run_id, category, criterion, kind, title, detail, evidence) "
            "SELECT %s, category, criterion, kind, title, detail, evidence FROM findings "
            "WHERE run_id = %s ORDER BY id",
            (run_id, saved["id"]),
        )
    return True


def fail(
    conn: psycopg.Connection,
    run_id: UUID,
    error: str,
    cost_usd: float = 0,
    usage: list | None = None,
) -> None:
    conn.execute(
        "UPDATE runs SET status = 'failed', error = %s, cost_usd = %s, usage = %s, "
        "finished_at = now() WHERE id = %s",
        (error, cost_usd, Jsonb(usage or []), run_id),
    )
    conn.execute("DELETE FROM chunks WHERE run_id = %s", (run_id,))


def get_run(conn: psycopg.Connection, run_id: UUID) -> dict | None:
    """A run with its findings. Private runs are never returned."""
    run = conn.execute(
        "SELECT id, repo, commit_sha, status, progress, error, score, scores, ratings, summary, "
        "fixes, checks, cost_usd::float8 AS cost_usd, report, created_at, finished_at "
        "FROM runs WHERE id = %s AND NOT private",
        (run_id,),
    ).fetchone()
    if run is not None:
        run["findings"] = conn.execute(
            "SELECT category, criterion, kind, title, detail, evidence FROM findings "
            "WHERE run_id = %s ORDER BY id",
            (run_id,),
        ).fetchall()
    return run
