"""What the waiting page shows. A step counts only after the review really finished it."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

from plumbline.domain.models import Category

READ, INDEXED, CHECKED = "read", "indexed", "checked"
TOTAL = 3 + len(Category) + 1  # the last one is the report, which ends the review


@dataclass(frozen=True)
class Step:
    title: str
    state: Literal["done", "current", "waiting"]


def steps(done: Collection[str]) -> list[Step]:
    rated = sum(c.value in done for c in Category)
    plan = [
        ("Read the repository", READ in done),
        ("Prepare its files for search", INDEXED in done),
        ("Check the facts", CHECKED in done),
        (f"Rate the five areas ({rated} of {len(Category)} done)", rated == len(Category)),
        ("Confirm the evidence and write the report", False),
    ]
    current = next(i for i, (_, finished) in enumerate(plan) if not finished)
    return [
        Step(title, "done" if finished else "current" if i == current else "waiting")
        for i, (title, finished) in enumerate(plan)
    ]


def finished(done: Collection[str]) -> int:
    """How many of the TOTAL parts are finished, without counting one twice."""
    return len({READ, INDEXED, CHECKED, *(c.value for c in Category)} & set(done))
