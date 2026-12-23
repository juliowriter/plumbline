"""Decides which files of a repository are worth reading, within fixed limits."""

import re
from dataclasses import dataclass

VENDORED = re.compile(
    r"(^|/)(node_modules|vendor|dist|build|\.next|\.venv|venv|__pycache__|coverage|\.git)/"
)
SOURCE = re.compile(
    r"\.(py|ts|tsx|js|jsx|mjs|cjs|php|rb|go|rs|java|kt|cs|swift|scala|ex|exs|vue|svelte|jsp)$"
)
TEST_FILE = re.compile(
    r"(^|/)(tests?|__tests__|spec|specs)/.*\.\w+$"
    r"|(^|/)test_[^/]+\.py$|_test\.(py|go)$|\.(test|spec)\.\w+$|Test\.(php|java|kt|cs)$"
)
RULES_FILE = re.compile(
    r"^(CLAUDE\.md|AGENTS\.md|GEMINI\.md|\.cursorrules|\.windsurfrules"
    r"|\.claude/CLAUDE\.md|\.github/copilot-instructions\.md|\.cursor/rules/[^/]+\.mdc?)$",
    re.I,
)
README = re.compile(r"^(docs/|\.github/)?readme(\.\w+)?$", re.I)
WORKFLOW = re.compile(
    r"^(\.github/workflows/[^/]+\.ya?ml|\.gitlab-ci\.yml|\.circleci/config\.yml)$"
)
DEPLOY_SCRIPT = re.compile(r"(^|/)[^/]*deploy[^/]*\.(sh|bash|py|js|mjs|ts|php)$|(^|/)deploy$", re.I)
ENV_EXAMPLE = re.compile(r"(^|/)(\.env\.(example|sample|dist|template)|env\.example)$", re.I)
ENV_REAL = re.compile(r"(^|/)\.env(\.(?!example|sample|dist|template)[\w.-]+)?$", re.I)
MANIFEST = re.compile(
    r"(^|/)(package\.json|pyproject\.toml|requirements[^/]*\.txt|composer\.json|go\.mod"
    r"|Cargo\.toml|Gemfile|Makefile|pytest\.ini|tox\.ini|setup\.cfg|phpunit\.xml(\.dist)?"
    r"|(vitest|jest|playwright)\.config\.\w+)$"
)
PROSE = re.compile(r"\.(md|mdx|rst|adoc)$", re.I)
_LOG_EXT = r"(\.(md|mdx|rst|adoc|txt))"
DECISION_LOG = re.compile(
    rf"(^|/)((design|architecture)[-_])?(decisions?|decision[-_]?log|rationale){_LOG_EXT}$", re.I
)
DECISION_FOLDER = re.compile(rf"(^|/)(adrs?|rfcs?|decisions)/[^/]+{_LOG_EXT}$", re.I)
CHANGE_LOG = re.compile(
    rf"(^|/)(bugs?([-_]?log)?|change[-_]?log|changes|history|releases|release[-_]?notes"
    rf"|lessons([-_]learned)?|post[-_]?mortems?|incidents?){_LOG_EXT}$|(^|/)CHANGELOG$",
    re.I,
)
CHANGE_FOLDER = re.compile(rf"(^|/)(post[-_]?mortems?|incidents|bugs)/[^/]+{_LOG_EXT}$", re.I)
NOTES = re.compile(
    "|".join(p.pattern for p in (DECISION_LOG, DECISION_FOLDER, CHANGE_LOG, CHANGE_FOLDER))
    + r"|(^|/)(issues|key_facts)\.md$",
    re.I,
)
CONFIG = re.compile(
    r"(^|/)(Dockerfile|Procfile|[^/]+\.(ya?ml|toml|ini|cfg|conf|properties|xml))$", re.I
)
INDEX = re.compile(r"(^|/)(index|readme)\.(md|mdx|rst|adoc)$", re.I)
# A docs folder at the top or inside a package, but not inside tests, examples or templates
DOC = re.compile(
    r"^(?:(?!(?:tests?|__tests__|specs?|fixtures|examples?|templates?)/)[^/]+/){0,3}?"
    r"(docs?|documentation|wiki)/.*\.(md|mdx|rst|adoc)$",
    re.I,
)
AI_DOC = re.compile(
    r"^\.(claude|agents|cursor)/(skills/.+\.md|rules/.+\.mdc?)$|.+/(CLAUDE|AGENTS)\.md$", re.I
)
DOC_MENU = re.compile(
    r"(^|/)(mkdocs\.ya?ml|sidebars\.\w+|_sidebar\.md|SUMMARY\.md|mint\.json)$"
    r"|(^|/)\.vitepress/config\.\w+$|^docs?/docs\.json$|^docs\.json$|^(docs?/)?llms\.txt$"
    r"|(^|/)docs?/(source/)?index\.rst$",
    re.I,
)
MCP_CONFIG = re.compile(r"^(\.mcp\.json|\.(cursor|vscode)/mcp\.json)$")
HOOK = re.compile(
    r"^(\.husky/[^/]+|\.githooks/[^/]+|\.pre-commit-config\.yaml|\.claude/settings\.json)$"
)


@dataclass(frozen=True)
class Limits:
    max_files: int = 150
    max_file_bytes: int = 100_000
    max_total_bytes: int = 1_500_000
    max_other_prose: int = 40  # pages outside docs folders, which may be product content


def is_source(path: str) -> bool:
    return bool(SOURCE.search(path)) and not VENDORED.search(path)


def is_test(path: str) -> bool:
    return is_source(path) and bool(TEST_FILE.search(path))


OTHER_PROSE = 6


def _priority(path: str) -> int | None:
    """Lower is read first. None is never read."""
    if VENDORED.search(path):
        return None
    groups = (
        (RULES_FILE, README),
        (WORKFLOW, DEPLOY_SCRIPT, MANIFEST, ENV_REAL),
        (ENV_EXAMPLE, NOTES, MCP_CONFIG, HOOK, DOC_MENU),
    )
    for rank, patterns in enumerate(groups):
        if any(p.search(path) for p in patterns):
            return rank
    if path == ".gitignore":
        return 2
    if DOC.search(path) or AI_DOC.search(path):
        return 3 if INDEX.search(path) else 4
    if CONFIG.search(path):
        return 5
    if PROSE.search(path):
        return OTHER_PROSE
    if is_source(path):
        return 7
    return None


def _spread(paths: list[str]) -> list[str]:
    """Interleave folders so a sample covers the whole code base, not just the first one."""
    folders: dict[str, list[str]] = {}
    for path in sorted(paths):
        folders.setdefault(path.rpartition("/")[0], []).append(path)
    ordered: list[str] = []
    queues = list(folders.values())
    while queues:
        ordered += [q.pop(0) for q in queues]
        queues = [q for q in queues if q]
    return ordered


def select_files(sizes: dict[str, int], limits: Limits) -> tuple[list[str], list[str]]:
    """Return (paths to read, relevant paths skipped because of a limit)."""
    ranked: dict[int, list[str]] = {}
    for path in sizes:
        rank = _priority(path)
        if rank is not None:
            ranked.setdefault(rank, []).append(path)

    chosen: list[str] = []
    skipped: list[str] = []
    total = 0
    for rank in sorted(ranked):
        room = limits.max_other_prose if rank == OTHER_PROSE else limits.max_files
        for path in _spread(ranked[rank]):
            size = sizes[path]
            fits = size <= limits.max_file_bytes and total + size <= limits.max_total_bytes
            if fits and room and len(chosen) < limits.max_files:
                chosen.append(path)
                room -= 1
                total += size
            else:
                skipped.append(path)
    return chosen, skipped
