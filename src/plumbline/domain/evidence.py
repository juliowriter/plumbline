"""Evidence helpers: building quotes and proving that a quote exists."""

import re
from collections.abc import Iterable

from plumbline.domain.models import Evidence, EvidenceKind, RepoSnapshot

MAX_QUOTE = 240


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def line_evidence(path: str, content: str, pattern: re.Pattern[str]) -> Evidence | None:
    """Evidence for the first line matching `pattern`."""
    for number, line in enumerate(content.splitlines(), 1):
        if pattern.search(line):
            return Evidence(EvidenceKind.FILE, path, number, line.strip()[:MAX_QUOTE])
    return None


def first_line(path: str, content: str) -> Evidence:
    """Evidence that a file exists: its first non-blank line."""
    return line_evidence(path, content, re.compile(r"\S")) or Evidence(EvidenceKind.FILE, path)


def absence(*searched: str) -> Evidence:
    return Evidence(EvidenceKind.ABSENCE, searched=searched)


def is_valid(evidence: Evidence, repo: RepoSnapshot) -> bool:
    """True when the evidence can be found in what was actually read."""
    if evidence.kind is EvidenceKind.ABSENCE:
        return bool(evidence.searched)
    if evidence.kind is EvidenceKind.PATH:
        return evidence.path in repo.paths
    if evidence.kind is EvidenceKind.REDACTED:
        return evidence.path in repo.paths and not evidence.quote
    quote = _normalize(evidence.quote)
    if evidence.kind is EvidenceKind.COMMIT:
        return bool(quote) and any(
            c.sha == evidence.path and quote in _normalize(c.message) for c in repo.commits
        )
    if evidence.kind is EvidenceKind.RELEASE:
        return bool(quote) and any(
            r.tag == evidence.path and quote in _normalize(r.notes) for r in repo.releases
        )
    if evidence.path not in repo.files:
        return False
    content = repo.files[evidence.path]
    if not quote:  # only an empty file may be cited without a quote
        return not content.strip()
    return quote in _normalize(content)


def all_valid(items: Iterable[Evidence], repo: RepoSnapshot) -> bool:
    return all(is_valid(e, repo) for e in items)
