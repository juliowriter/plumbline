"""Evaluation maths. Pure: hand scores and results in, numbers out."""

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass

from plumbline.domain.models import Category

CATEGORIES = tuple(c.value for c in Category)
Scores = Mapping[str, int]


@dataclass(frozen=True)
class Agreement:
    cells: int
    within_one: float
    exact: float
    average_difference: float  # above zero: the tool is more generous than the person
    best_constant: float  # what always answering one same score would reach


def agreement(pairs: Iterable[tuple[int, int]]) -> Agreement:
    """Compare (hand score, tool score) pairs."""
    pairs = list(pairs)
    if not pairs:
        return Agreement(0, 0.0, 0.0, 0.0, 0.0)
    n = len(pairs)
    return Agreement(
        n,
        sum(abs(h - t) <= 1 for h, t in pairs) / n,
        sum(h == t for h, t in pairs) / n,
        sum(t - h for h, t in pairs) / n,
        max(sum(abs(h - guess) <= 1 for h, _ in pairs) for guess in range(5)) / n,
    )


def complete(scores: Scores | None) -> bool:
    return scores is not None and all(scores.get(c) in range(5) for c in CATEGORIES)


def summarize(cases: list[dict], hand: Mapping[str, Scores]) -> dict:
    """`cases` hold alias, group, scores, evidence, valid, cost_usd, seconds, error."""
    done = [c for c in cases if not c.get("error")]

    def pairs(chosen: list[dict], category: str | None = None) -> list[tuple[int, int]]:
        return [
            (hand[c["alias"]][k], c["scores"][k])
            for c in chosen for k in CATEGORIES if category in (None, k)
        ]  # fmt: skip

    groups = sorted({c["group"] for c in done})
    evidence = sum(c["evidence"] for c in done)
    paid = [c["cost_usd"] for c in done if c["cost_usd"]]
    seconds = sorted(c["seconds"] for c in done if c["seconds"])
    return {
        "repositories": len(done),
        "failed": len(cases) - len(done),
        "groups": {
            g: asdict(agreement(pairs([c for c in done if c["group"] == g]))) for g in groups
        },
        "categories": {k: asdict(agreement(pairs(done, k))) for k in CATEGORIES},
        "evidence": evidence,
        "evidence_valid": sum(c["valid"] for c in done) / evidence if evidence else 0.0,
        "average_cost_usd": sum(paid) / len(paid) if paid else 0.0,
        "median_seconds": seconds[len(seconds) // 2] if seconds else 0.0,
    }


def hit_rate(ranks: list[int | None]) -> dict:
    """`ranks` is the place of the first right file for each question, from 1, or None."""
    n = len(ranks) or 1
    return {
        "questions": len(ranks),
        "top_1": sum(r == 1 for r in ranks) / n,
        "top_3": sum(r is not None and r <= 3 for r in ranks) / n,
        "top_5": sum(r is not None and r <= 5 for r in ranks) / n,
    }


def gate(now: dict, baseline: dict, allowed_drop: float) -> list[str]:
    """Reasons to stop a change. An empty list means that it may pass."""
    problems = []
    if now["failed"]:
        problems.append(f"{now['failed']} reviews failed")
    if now["evidence_valid"] < 1:
        problems.append(f"only {now['evidence_valid']:.1%} of the evidence is valid")
    for name, before in baseline["groups"].items():
        after = now["groups"].get(name)
        if after is None:
            problems.append(f"no results for {name}")
            continue
        for measure in ("within_one", "exact"):
            if after[measure] < before[measure] - allowed_drop:
                problems.append(
                    f"{name}: {measure} fell from {before[measure]:.0%} to {after[measure]:.0%}"
                )
    return problems
