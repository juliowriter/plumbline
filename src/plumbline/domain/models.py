"""Types shared by the checks, the scoring and the readers. No I/O here."""

from dataclasses import dataclass, field
from enum import StrEnum


class Category(StrEnum):
    PROJECT_RULES = "project_rules"
    DOCUMENTATION = "documentation"
    TESTS = "tests"
    DEPLOY_SAFETY = "deploy_safety"
    CHANGE_HISTORY = "change_history"


class EvidenceKind(StrEnum):
    FILE = "file"  # path, line and quote
    COMMIT = "commit"  # SHA in `path`, quoted message
    RELEASE = "release"  # tag in `path`, quoted release notes
    PATH = "path"  # the file exists, but its content was not read
    ABSENCE = "absence"  # nothing found; `searched` says where we looked
    REDACTED = "redacted"  # a secret: path and line only, never the value


@dataclass(frozen=True)
class Evidence:
    kind: EvidenceKind
    path: str = ""
    line: int | None = None
    quote: str = ""
    searched: tuple[str, ...] = ()


@dataclass(frozen=True)
class CheckResult:
    """One deterministic check. `score` is 0-4, or None when it does not apply."""

    id: str
    category: Category
    score: int | None
    summary: str
    evidence: tuple[Evidence, ...] = ()


@dataclass(frozen=True)
class Commit:
    sha: str
    message: str


@dataclass(frozen=True)
class Release:
    tag: str
    notes: str


@dataclass(frozen=True)
class RepoSnapshot:
    """What was read from a repository at one commit."""

    full_name: str
    commit_sha: str
    private: bool
    paths: tuple[str, ...]
    files: dict[str, str] = field(repr=False)
    commits: tuple[Commit, ...] = ()
    releases: tuple[Release, ...] = ()
    tree_truncated: bool = False
    unread: tuple[str, ...] = ()  # selected or relevant, but skipped by a limit
