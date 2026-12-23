"""Builds the Markdown report. All repository text is escaped or put in code spans."""

import re
from dataclasses import dataclass

from plumbline.domain.findings import Finding
from plumbline.domain.models import Category, CheckResult, Evidence, EvidenceKind, RepoSnapshot

NAMES = {
    Category.PROJECT_RULES: "Project rules",
    Category.DOCUMENTATION: "Documentation",
    Category.TESTS: "Tests",
    Category.DEPLOY_SAFETY: "Deploy safety",
    Category.CHANGE_HISTORY: "Change history",
}


@dataclass(frozen=True)
class Fix:
    title: str
    why: str
    how: str
    refs: tuple[str, ...]  # ids of the checks and findings it answers


@dataclass(frozen=True)
class Review:
    total: int
    scores: dict[Category, int]
    ratings: dict[str, int | None]
    checks: list[CheckResult]
    findings: list[Finding]
    summary: str
    fixes: list[Fix]


def plain(text: str) -> str:
    """Text that can't add links, images, HTML or structure. Code spans are kept."""
    parts = re.split(r"`([^`]+)`", " ".join(text.split()))
    return "".join(
        code(part) if i % 2 else re.sub(r"([\\`*_\[\]<>|#])", r"\\\1", part)
        for i, part in enumerate(parts)
    )


def code(text: str) -> str:
    text = " ".join(text.split())
    fence = "`" * (max((len(run) for run in re.findall(r"`+", text)), default=0) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def cite(e: Evidence) -> str:
    if e.kind is EvidenceKind.ABSENCE:
        return "Looked in: " + ", ".join(code(s) for s in e.searched)
    if e.kind is EvidenceKind.PATH:
        return f"{code(e.path)} (contents not read)"
    if e.kind is EvidenceKind.REDACTED:
        return f"{code(f'{e.path}:{e.line}')} (value hidden)"
    where = {
        EvidenceKind.COMMIT: f"commit {e.path[:10]}",
        EvidenceKind.RELEASE: f"release {e.path}",
    }.get(e.kind, f"{e.path}:{e.line}")
    return f"{code(where)} {code(e.quote[:240])}" if e.quote else code(where)


def build(repo: RepoSnapshot, review: Review) -> str:
    out = [
        f"# Readiness report: {plain(repo.full_name)}",
        "",
        f"**{review.total} out of 100** at commit {code(repo.commit_sha[:10])}",
        "",
        plain(review.summary),
        "",
        "| Category | Score |",
        "|---|---|",
        *(f"| {NAMES[c]} | {review.scores[c]} of 4 |" for c in Category),
        "",
        "## What to fix first",
        "",
    ]
    for number, fix in enumerate(review.fixes, 1):
        out += [f"{number}. **{plain(fix.title)}** {plain(fix.why)} {plain(fix.how)}"]
    if not review.fixes:
        out += ["Nothing important was found."]
    for category in Category:
        out += ["", f"## {NAMES[category]}: {review.scores[category]} of 4", ""]
        for kind, label in (("problem", "Problem"), ("strength", "Strength")):
            for f in review.findings:
                if f.category is category and f.kind == kind:
                    out += [f"- **{label}: {plain(f.title)}** {plain(f.detail)}"]
                    out += [f"  - {cite(f.evidence)}"]
        out += ["", "Facts:", ""]
        for check in review.checks:
            if check.category is category:
                score = "not applicable" if check.score is None else f"{check.score} of 4"
                out += [f"- {plain(check.summary)} ({score})"]
                if check.score is not None and check.score < 4:
                    out += [f"  - {cite(e)}" for e in check.evidence[:3]]
    out += ["", "## What was read", ""]
    out += [f"{len(repo.files)} of {len(repo.paths)} files were read."]
    if repo.unread:
        shown = ", ".join(code(p) for p in repo.unread[:10])
        out += [f"{len(repo.unread)} relevant files were skipped because of limits: {shown}"]
    if repo.tree_truncated:
        out += ["GitHub cut the file list short, so some results may be wrong."]
    unrated = [name for name, rating in review.ratings.items() if rating is None]
    if unrated:
        out += [f"Not rated, because no evidence held up: {', '.join(code(n) for n in unrated)}."]
    return "\n".join(out) + "\n"
