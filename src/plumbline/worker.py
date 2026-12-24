"""Takes queued runs and reviews them. Public repositories only."""

import logging
import signal
import threading
from collections.abc import Callable

import psycopg
from botocore.exceptions import BotoCoreError, ClientError

from plumbline.config import Settings
from plumbline.github.reader import GitHubReader
from plumbline.providers.base import ModelError
from plumbline.service import Reviewer, make_reviewer
from plumbline.store import db
from plumbline.store.queue import Queue, TableQueue, make_queue

log = logging.getLogger("plumbline.worker")
POLL_SECONDS = 2


def process_one(
    conn: psycopg.Connection, reviewer: Callable[[], Reviewer], queue: Queue | None = None
) -> bool:
    """Handle one run. False when the queue is empty."""
    with (queue or TableQueue()).take(conn) as run:
        if run is None:
            return False
        try:
            ready = reviewer()
        except ModelError as error:
            log.error("reviews are not possible: %s", error)
            db.fail(conn, run["id"], "The review service is not available right now")
            return True
        ready.run(run["id"], run["repo"])
        return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for name in ("httpx", "httpx2", "botocore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    settings = Settings()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    queue = make_queue(settings.queue_url, settings.aws_region)
    log.info("worker started")
    with GitHubReader(settings.github_token.get_secret_value()) as reader:
        while not stop.is_set():
            try:
                with db.connect(settings.database_url.get_secret_value()) as conn:
                    while not stop.is_set():
                        if not process_one(
                            conn, lambda: make_reviewer(settings, conn, reader), queue
                        ):  # noqa: B023
                            stop.wait(0 if queue.waits else POLL_SECONDS)
            except psycopg.OperationalError:
                log.warning("database unavailable, retrying")
                stop.wait(5)
            except (BotoCoreError, ClientError) as error:
                log.warning("queue unavailable, retrying: %s", type(error).__name__)
                stop.wait(5)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
