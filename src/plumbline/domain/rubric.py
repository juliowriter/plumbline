"""What the model rates, with a definition for every score. Also used for hand scoring."""

from collections.abc import Callable
from dataclasses import dataclass

from plumbline.domain import comments, docs, selection
from plumbline.domain.models import Category, RepoSnapshot


@dataclass(frozen=True)
class Criterion:
    id: str
    category: Category
    question: str
    levels: tuple[str, str, str, str, str]  # what earns 0, 1, 2, 3 and 4


CRITERIA: tuple[Criterion, ...] = (
    Criterion(
        "rules_coverage",
        Category.PROJECT_RULES,
        "Do the rules tell an AI what it needs to work on this project safely?",
        (
            "No project-specific guidance",
            "Names the project or one command, little else",
            "Covers some of: stack, commands, conventions, environments",
            "Covers all four, with small gaps or some vague rules",
            "Covers all four with specific rules, and says what needs a person's approval",
        ),
    ),
    Criterion(
        "rules_known_mistakes",
        Category.PROJECT_RULES,
        "Do the rules warn about mistakes that are specific to this project?",
        (
            "No warnings",
            "Only general warnings that fit any project",
            "One or two specific traps",
            "Several specific traps, some without saying what to do instead",
            "Several specific traps, each with what goes wrong or what to do instead",
        ),
    ),
    Criterion(
        "docs_quality",
        Category.DOCUMENTATION,
        "Would the documentation let a newcomer or an AI understand and operate the project? "
        "Judge the result, not the format.",
        (
            "Nothing useful",
            "A template README or a few loose notes",
            "Explains setup or structure, but not both, or relies on documents outside the "
            "repository",
            "Explains architecture and operation, with gaps or parts that are hard to find",
            "Explains architecture and operation in detail, and the right page is easy to find "
            "through indexes, a menu, AI skills or search",
        ),
    ),
    Criterion(
        "docs_match_code",
        Category.DOCUMENTATION,
        "Do checkable claims in the documentation agree with the code?",
        (
            "The documentation describes something else, or makes no checkable claims",
            "Several important claims are wrong",
            "Mostly right, with one important claim wrong",
            "Right, with small details wrong or missing",
            "Every claim that could be checked is right",
        ),
    ),
    Criterion(
        "business_logic_covered",
        Category.TESTS,
        "Do the tests protect the rules that matter most in this project?",
        (
            "No meaningful tests",
            "Only sample tests, or checks that something loads",
            "Some rules tested; the most important ones are not",
            "The important rules are tested, with few edge cases",
            "The important rules are tested, including edge cases and failures",
        ),
    ),
    Criterion(
        "deploy_quality",
        Category.DEPLOY_SAFETY,
        "Would the deploy process catch a bad version and recover from it?",
        (
            "No process",
            "Scripted, but errors can go unnoticed",
            "Stops on errors, but doesn't check the new version, or ignores the result",
            "Checks the new version, but recovery is manual or incomplete",
            "Checks the new version and recovers by itself when the check fails",
        ),
    ),
    Criterion(
        "history_quality",
        Category.CHANGE_HISTORY,
        "Can someone learn from the history why things are the way they are?",
        (
            "No reasons recorded anywhere",
            "A few changes described, without reasons",
            "Some decisions or bugs explained",
            "Decisions and bugs explained, with gaps or missing reasons",
            "Decisions with reasons, and bugs with causes and lessons, kept up to date",
        ),
    ),
)


def criteria_for(category: Category) -> tuple[Criterion, ...]:
    return tuple(c for c in CRITERIA if c.category is category)


def _any(repo: RepoSnapshot, test: Callable[[str], object]) -> bool:
    return any(test(p) and text.strip() for p, text in repo.files.items())


def _has_docs(repo: RepoSnapshot) -> bool:
    known = set(docs.documents(repo))
    return bool(comments.commented(repo).share) or _any(
        repo,
        lambda p: p in known or selection.AI_DOC.search(p) or selection.README.search(p),
    )


_MATERIAL: dict[str, Callable[[RepoSnapshot], bool]] = {
    "rules_coverage": lambda r: _any(r, selection.RULES_FILE.search),
    "rules_known_mistakes": lambda r: _any(r, selection.RULES_FILE.search),
    "docs_quality": _has_docs,
    "docs_match_code": _has_docs,
    "business_logic_covered": lambda r: _any(r, selection.is_test),
    "deploy_quality": lambda r: _any(
        r, lambda p: selection.DEPLOY_SCRIPT.search(p) or selection.WORKFLOW.search(p)
    ),
    "history_quality": lambda r: _any(r, selection.NOTES.search) or bool(r.commits or r.releases),
}


def has_material(criterion: Criterion, repo: RepoSnapshot) -> bool:
    """False when there is nothing to rate. The rating is then 0, and no model is asked."""
    return _MATERIAL[criterion.id](repo)


# What a whole category looks like at each score. The owner scores the golden set with these.
CATEGORY_LEVELS: dict[Category, tuple[str, str, str, str, str]] = {
    Category.PROJECT_RULES: (
        "No rules file for AI agents",
        "A rules file with general advice, or one that is out of date",
        "Some project guidance: part of the stack, commands, conventions and environments",
        "Most of that guidance, specific to the project, with some known traps or pointers to docs",
        "All of it, short and specific: traps, what needs approval, and the way to the docs",
    ),
    Category.DOCUMENTATION: (
        "Nothing useful",
        "A template README or a few loose notes",
        "Explains setup or structure but not both, or lives mostly in comments or outside the repo",
        "Explains how it is built and how to run it, with gaps or pages that are hard to find",
        "Explains both in detail, matches the code, and the right page is easy to find",
    ),
    Category.TESTS: (
        "No meaningful tests",
        "Only sample tests",
        "Real tests, but nothing stops a change when they fail; or few tests behind a gate",
        "The important rules are tested, and a failed test stops the deploy or the merge",
        "Important rules and edge cases are tested automatically on every push",
    ),
    Category.DEPLOY_SAFETY: (
        "No deploy process in the repo",
        "Steps by hand, a script that hides errors, or a committed secret",
        "A script that stops on errors, without checking the new version",
        "Scripted, checks the new version, and can go back to the previous one",
        "All of that, recovers by itself, and tests run on every push before a deploy",
    ),
    Category.CHANGE_HISTORY: (
        "Nothing can be learned: vague commits, no notes",
        "Readable commits, but no reasons",
        "A few decisions or bugs are explained",
        "Decisions and bugs are explained, with gaps or missing reasons",
        "Decisions with reasons, bugs with causes and lessons, clear commits, locked dependencies",
    ),
}
