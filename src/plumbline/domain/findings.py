"""Findings: what the model claims, and which claims survive a check in code."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from plumbline.domain.evidence import is_valid
from plumbline.domain.models import Category, Evidence, EvidenceKind, RepoSnapshot

COMMIT_PATH = re.compile(r"^commit:([0-9a-f]{7,40})$")
MIN_QUOTE = 8


@dataclass(frozen=True)
class Finding:
    category: Category
    criterion: str
    kind: Literal["strength", "problem"]
    title: str
    detail: str
    evidence: Evidence


def locate(path: str, quote: str, repo: RepoSnapshot) -> Evidence | None:
    """Turn a quoted source into evidence, or None when the quote isn't there."""
    quote = quote.strip()
    if len(quote) < MIN_QUOTE:
        return None
    if match := COMMIT_PATH.match(path):
        sha = next((c.sha for c in repo.commits if c.sha.startswith(match.group(1))), "")
        evidence = Evidence(EvidenceKind.COMMIT, sha, None, quote)
        return evidence if is_valid(evidence, repo) else None
    if path.startswith("release:"):
        evidence = Evidence(EvidenceKind.RELEASE, path.removeprefix("release:"), None, quote)
        return evidence if is_valid(evidence, repo) else None
    evidence = Evidence(EvidenceKind.FILE, path, None, quote)
    if not is_valid(evidence, repo):
        return None
    return Evidence(EvidenceKind.FILE, path, _line_of(repo.files[path], quote), quote)


def _line_of(content: str, quote: str) -> int:
    """Line where the quote starts. Quotes may span lines and differ in spacing."""
    pattern = r"\s+".join(re.escape(word) for word in quote.split())
    match = re.search(pattern, content)
    return content.count("\n", 0, match.start()) + 1 if match else 1


def unsupported(criteria: Iterable[str], findings: Iterable[Finding]) -> set[str]:
    """Criteria left without a single confirmed finding."""
    return set(criteria) - {f.criterion for f in findings}
