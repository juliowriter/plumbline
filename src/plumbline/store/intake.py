"""Decides whether a visitor may start a review, and keeps the day's spending in bounds."""

import hashlib
import hmac
import ipaddress
from dataclasses import dataclass
from datetime import date
from uuid import UUID

import psycopg

LOCK = 72432


class Refused(Exception):
    """The message is shown to the visitor."""


@dataclass(frozen=True)
class DailyLimits:
    reviews_per_visitor: int = 3
    requests_per_visitor: int = 20  # saved reports and typing errors are free, but not endless
    usd: float = 5.0
    usd_per_review: float = 0.5


def visitor_id(address: str, secret: str, day: date) -> str:
    """The same visitor on the same day gives the same value; nothing leads back to them."""
    try:
        ip = ipaddress.ip_address(address)
        if ip.version == 6:  # one household or server usually has a whole /64
            address = str(ipaddress.ip_network((ip, 64), strict=False))
    except ValueError:
        address = "unknown"
    return hmac.new(secret.encode(), f"{day}|{address}".encode(), hashlib.sha256).hexdigest()


def request_review(
    conn: psycopg.Connection, repo: str, visitor: str, limits: DailyLimits
) -> tuple[UUID, bool]:
    """The run to look at, and whether it is new. Raises Refused past a limit."""
    with conn.transaction():
        # One decision at a time, or two visitors could both take the last of the budget
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK,))
        waiting = conn.execute(
            "SELECT id FROM runs WHERE lower(repo) = lower(%s) AND status IN ('queued', 'running') "
            "AND visitor IS NOT NULL ORDER BY created_at LIMIT 1",
            (repo,),
        ).fetchone()
        if waiting:
            return waiting["id"], False
        today = conn.execute(
            """
            SELECT count(*) FILTER (WHERE visitor = %(visitor)s) AS requests,
                   count(*) FILTER (
                       WHERE visitor = %(visitor)s
                       AND NOT (status IN ('done', 'failed') AND coalesce(cost_usd, 0) = 0)
                   ) AS reviews,
                   coalesce(sum(cost_usd), 0)::float8
                       + %(each)s * count(*) FILTER (WHERE status IN ('queued', 'running')) AS usd
            FROM runs WHERE created_at >= date_trunc('day', now(), 'UTC')
            """,
            {"visitor": visitor, "each": limits.usd_per_review},
        ).fetchone()
        if today["reviews"] >= limits.reviews_per_visitor:
            raise Refused(
                f"You have used your {limits.reviews_per_visitor} reviews for today. "
                "Come back tomorrow."
            )
        if today["requests"] >= limits.requests_per_visitor:
            raise Refused("Too many requests today. Come back tomorrow.")
        if today["usd"] + limits.usd_per_review > limits.usd:
            raise Refused("Today's budget for reviews is used up. Come back tomorrow.")
        row = conn.execute(
            "INSERT INTO runs (repo, visitor) VALUES (%s, %s) RETURNING id", (repo, visitor)
        ).fetchone()
    return row["id"], True


def latest_report(conn: psycopg.Connection, repo: str) -> UUID | None:
    row = conn.execute(
        "SELECT id FROM runs WHERE lower(repo) = lower(%s) AND status = 'done' AND NOT private "
        "ORDER BY finished_at DESC LIMIT 1",
        (repo,),
    ).fetchone()
    return row["id"] if row else None
