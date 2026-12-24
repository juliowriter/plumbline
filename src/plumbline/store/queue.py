"""How the API tells the worker about a run. The `runs` table stays the source of truth."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol
from uuid import UUID

import psycopg

from plumbline.store import db

log = logging.getLogger("plumbline.queue")


class Queue(Protocol):
    waits: bool  # whether `take` itself waits for work

    def send(self, run_id: UUID) -> None: ...

    def take(self, conn: psycopg.Connection) -> Any:
        """A context manager that gives a claimed run, or None after a short wait."""


class TableQueue:
    """The table alone, for development."""

    waits = False

    def send(self, run_id: UUID) -> None:
        pass

    @contextmanager
    def take(self, conn: psycopg.Connection) -> Iterator[dict | None]:
        yield db.claim(conn)


class SqsQueue:
    """A message is only removed after its run is handled, so a crash brings it back."""

    waits = True

    def __init__(self, client: Any, url: str) -> None:
        self._sqs = client
        self._url = url

    def send(self, run_id: UUID) -> None:
        self._sqs.send_message(QueueUrl=self._url, MessageBody=str(run_id))

    @contextmanager
    def take(self, conn: psycopg.Connection) -> Iterator[dict | None]:
        answer = self._sqs.receive_message(
            QueueUrl=self._url, MaxNumberOfMessages=1, WaitTimeSeconds=20
        )
        message = next(iter(answer.get("Messages", ())), None)
        if message is None:
            yield None
            return
        try:
            run_id = UUID(message["Body"])
        except ValueError:
            log.warning("dropped a message that is not a run")
            run_id = None
        run = db.claim(conn, run_id) if run_id else None
        yield run
        if run is None and run_id and db.is_open(conn, run_id):
            return  # another worker may still have it; look again when the message returns
        self._sqs.delete_message(QueueUrl=self._url, ReceiptHandle=message["ReceiptHandle"])


def make_queue(url: str, region: str) -> Queue:
    if not url:
        return TableQueue()
    import boto3

    return SqsQueue(boto3.client("sqs", region_name=region), url)
