"""Turns check results and the model's ratings into scores. The model never sees this."""

import math
from collections.abc import Iterable, Mapping

from plumbline.domain.models import Category, CheckResult

# What the model rates, 0-4. Code cannot judge these.
QUALITY_CRITERIA: dict[Category, tuple[str, ...]] = {
    Category.PROJECT_RULES: ("rules_coverage", "rules_known_mistakes"),
    Category.DOCUMENTATION: ("docs_quality", "docs_match_code"),
    Category.TESTS: ("business_logic_covered",),
    Category.DEPLOY_SAFETY: ("deploy_quality",),
    Category.CHANGE_HISTORY: ("history_quality",),
}


def cap(category: Category, checks: Iterable[CheckResult]) -> int:
    """The highest score a category can reach, given its hard facts."""
    score = {c.id: c.score for c in checks}
    limit = 4
    if category is Category.PROJECT_RULES and score.get("rules_file") == 0:
        limit = 0
    if category is Category.TESTS and (score.get("test_gate") or 0) < 3:
        limit = 2
    if category in (Category.TESTS, Category.DEPLOY_SAFETY) and score.get("test_gate") != 4:
        limit = min(limit, 3)
    if category is Category.DEPLOY_SAFETY and score.get("no_secrets") == 0:
        limit = min(limit, 1)
    return limit


def category_score(
    category: Category, checks: Iterable[CheckResult], ratings: Mapping[str, int]
) -> int:
    """Average of facts and ratings, rounded half up, then capped."""
    checks = list(checks)
    missing = [c for c in QUALITY_CRITERIA[category] if c not in ratings]
    if missing:
        raise ValueError(f"missing ratings for {category}: {', '.join(missing)}")
    rated = [ratings[c] for c in QUALITY_CRITERIA[category]]
    if any(not 0 <= r <= 4 for r in rated):
        raise ValueError("ratings must be between 0 and 4")
    values = [c.score for c in checks if c.category is category and c.score is not None] + rated
    return min(cap(category, checks), math.floor(sum(values) / len(values) + 0.5))


def total_score(scores: Mapping[Category, int]) -> int:
    if set(scores) != set(Category):
        raise ValueError("every category needs a score")
    return round(sum(scores.values()) / (4 * len(Category)) * 100)
