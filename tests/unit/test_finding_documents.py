"""Documents and logs are recognized by what they say, not only by where they are."""

from dataclasses import replace

from plumbline.agent import prompts
from plumbline.domain import checks, docs, selection
from plumbline.domain.evidence import all_valid
from plumbline.domain.findings import locate
from plumbline.domain.models import Category, Release
from plumbline.domain.secrets import redact
from tests.helpers import repo

CODE = {"src/pay.ts": "x\n", "src/login.ts": "x\n", "README.md": "# App\n"}
ABOUT = "# How it works\nMoney is handled in `src/pay.ts` and sign-in in `src/login.ts`.\n"


def score(name, files, **changes):
    r = replace(repo(files), **changes)
    found = next(c for c in checks.run_checks(r) if c.id == name)
    assert all_valid(found.evidence, r), found
    return found.score


def test_pages_about_the_code_count_in_any_folder():
    files = {**CODE, "internal/how.md": ABOUT, "SYSTEM.md": ABOUT}
    assert docs.documents(repo(files)) == ["internal/how.md", "SYSTEM.md"]


def test_product_content_is_not_documentation():
    files = {
        **CODE,
        "content/blog/hello.md": "# Hello\nEdit `package.json` and run `npm start`.\n",
        "prompts/reply.md": "You are a helpful assistant.\n",
        "SECURITY.md": ABOUT,
        "tests/fixtures/page.md": ABOUT,
    }
    assert docs.documents(repo(files)) == []


def test_a_page_the_readme_links_to_counts():
    files = {**CODE, "README.md": "[Design](notes/design.md)\n", "notes/design.md": "# Design\n"}
    assert docs.documents(repo(files)) == ["notes/design.md"]


def test_a_folder_counts_as_a_whole_when_most_of_it_does():
    files = {**CODE, "kb/a.md": ABOUT, "kb/b.md": ABOUT, "kb/c.md": "# Words\n"}
    assert len(docs.documents(repo(files, extra_paths=("kb/unread.md",)))) == 4
    files |= {f"kb/post{i}.md": "# Post\n" for i in range(5)}
    assert docs.documents(repo(files)) == ["kb/a.md", "kb/b.md"]


def test_a_readme_beside_the_code_is_a_page_not_an_index():
    files = {**CODE, "src/README.md": "Start in `pay.ts`; see `login.ts` too.\n"}
    r = repo(files)
    assert docs.pages(r) == ["src/README.md"]
    assert docs.pages(repo({"docs/INDEX.md": "x\n", "docs/a.md": "x\n"})) == ["docs/a.md"]


def test_rules_may_point_to_any_folder():
    files = {**CODE, "internal/how.md": ABOUT}
    assert score("rules_navigation", {**files, "CLAUDE.md": "Read `internal/how.md`.\n"}) == 4
    assert score("rules_navigation", {**files, "CLAUDE.md": "Read `internal/`.\n"}) == 4
    broken = {**files, "CLAUDE.md": "Read `internal/how.md` and `internal/gone.md`.\n"}
    assert score("rules_navigation", broken) == 2


def test_decisions_in_other_places():
    record = "# Use PostgreSQL\n## Context\nx\n## Decision\nx\n## Consequences\nx\n"
    names = [f"docs/design/{i}.md" for i in range(3)]
    assert score("decision_log", dict.fromkeys(names, record)) == 3
    assert score("decision_log", {f"rfcs/000{i}.md": "# Idea\n" for i in range(5)}) == 4
    section = "# App\n## Design decisions\n- one\n- two\n- three\n## Use\n- a\n- b\n- c\n"
    assert score("decision_log", {"README.md": section}) == 3
    assert score("decision_log", {"README.md": "# App\n## Decisions\nAsk Ana first.\n"}) == 0


def test_a_page_title_is_not_a_decision_section():
    page = "# Video: architecture and decisions\n## Parts\n- a\n- b\n- c\n"
    assert score("decision_log", {"docs/video.md": page}) == 0
    numbered = page + "## Decisions\n1. One library\n2. Keep old links\n3. No copies\n"
    assert score("decision_log", {"docs/video.md": numbered}) == 3


def test_a_stray_page_does_not_lower_findability():
    files = {**CODE, **{f"docs/a/{i}.md": "x\n" for i in range(9)}, "docs/a/INDEX.md": "x\n"}
    assert score("docs_index", files) == 4
    assert score("docs_index", {**files, "deploy/README.md": ABOUT}) == 4


def test_folder_rules_can_lead_to_documents():
    files = {**CODE, "CLAUDE.md": "# App\n", "SPEC.md": ABOUT, "deploy/README.md": ABOUT}
    assert score("docs_index", files) == 0
    files["app/CLAUDE.md"] = "See `../SPEC.md` and `../deploy/README.md`.\n"
    assert score("docs_index", files) == 4


def test_one_decision_record_is_one_entry():
    record = (
        "# One\n## Context\n## Decision\n## Options\n- a\n- b\n- c\n- d\n- e\n## Consequences\n"
    )
    assert score("decision_log", {"docs/adr/0001.md": record}) == 2


def test_changes_in_other_places():
    assert score("change_log", {"HISTORY.rst": "1.1\n-----\n* a\n* b\n* c\n"}) == 3
    assert score("change_log", {f"docs/post-mortems/{i}.md": "# Down\n" for i in range(5)}) == 4
    assert score("change_log", {"courses/lessons/1.md": "# Lesson\n"}) == 0


def test_github_releases_count_when_they_say_something():
    url = "**Full Changelog**: https://github.com/o/n/compare/v1...v2"
    notes = [Release(f"v{i}", "Adds login with email codes\n" + url) for i in range(3)]
    assert score("change_log", {}, releases=tuple(notes)) == 3
    assert score("change_log", {}, releases=(Release("v1", url), Release("v2", ""))) == 0


def test_releases_can_be_quoted_and_secrets_in_them_are_hidden():
    key = "AKIA" + "Q7R2M9KD4WTB6ZPL"
    r = replace(repo({}), releases=(Release("v1", f"Adds login with codes {key}"),))
    assert locate("release:v1", "Adds login with codes", r)
    assert locate("release:v2", "Adds login with codes", r) is None
    assert key not in repr(redact(r))


def test_searches_follow_the_documents():
    r = repo({**CODE, "internal/how.md": ABOUT})
    assert any("internal/how" in q.paths for q in prompts.queries(Category.DOCUMENTATION, r))
    assert prompts.queries(Category.TESTS, r) == prompts.QUERIES[Category.TESTS]


def test_product_content_cannot_crowd_out_the_code():
    sizes = {f"content/{i}.md": 10 for i in range(300)} | {f"src/{i}.py": 10 for i in range(50)}
    chosen, skipped = selection.select_files(sizes, selection.Limits())
    assert sum(p.endswith(".py") for p in chosen) == 50
    assert sum(p.endswith(".md") for p in chosen) == 40
    assert len(skipped) == 260
