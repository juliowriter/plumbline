"""Takes queued runs and reviews them. Public repositories only."""

import logging
import signal
import threading
from dataclasses import asdict

import psycopg

from plumbline.config import Settings
from plumbline.domain.checks import run_checks
from plumbline.github.reader import GitHubReader, RepoError
from plumbline.store import db

log = logging.getLogger("plumbline.worker")
POLL_SECONDS = 2


def process_one(conn: psycopg.Connection, reader: GitHubReader) -> bool:
    """Handle one run. False when the queue is empty."""
    run = db.claim(conn)
    if run is None:
        return False
    try:
        snapshot = reader.read(run["repo"])
        db.finish(conn, run["id"], snapshot.commit_sha, [asdict(r) for r in run_checks(snapshot)])
        log.info("run %s done", run["id"])
    except RepoError as error:
        db.fail(conn, run["id"], str(error))
        log.info("run %s refused: %s", run["id"], error)
    except psycopg.Error:
        raise
    except Exception:
        log.exception("run %s failed", run["id"])
        db.fail(conn, run["id"], "Something went wrong during the review")
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    log.info("worker started")
    with GitHubReader(settings.github_token.get_secret_value()) as reader:
        while not stop.is_set():
            try:
                with db.connect(settings.database_url.get_secret_value()) as conn:
                    while not stop.is_set():
                        if not process_one(conn, reader):
                            stop.wait(POLL_SECONDS)
            except psycopg.OperationalError:
                log.warning("database unavailable, retrying")
                stop.wait(5)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
