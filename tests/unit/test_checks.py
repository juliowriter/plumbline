import json

from plumbline.domain import checks
from plumbline.domain.evidence import all_valid
from plumbline.domain.models import EvidenceKind
from tests.helpers import repo

RULES = """# App
```bash
npm run build
npm test
./scripts/deploy.sh
```
See `docs/architecture/` and [decisions](docs/project_notes/decisions.md).
"""
GOOD = {
    "CLAUDE.md": RULES,
    "README.md": "# App\n\n## Use\n```\nnpm start\n```\n" + "text\n" * 20,
    "docs/architecture/INDEX.md": "# Architecture\n[About](ABOUT.md)\n",
    "docs/architecture/ABOUT.md": "# About\nHow it works\n",
    "docs/project_notes/decisions.md": "# Decisions\n" + "## One\ntext\n" * 5,
    "package.json": json.dumps({"scripts": {"test": "vitest run"}}),
    ".env.example": "API_KEY=\n",
    "scripts/deploy.sh": "set -e\nnpm test\n./smoke.sh || rollback\n",
    "src/pay.ts": "process.env.API_KEY\n",
    "tests/pay.test.ts": "test('pays')\n",
}


def scores(r):
    return {c.id: c.score for c in checks.run_checks(r)}


def test_well_run_repo():
    result = scores(repo(GOOD, extra_paths=("package-lock.json",)))
    full = {
        "rules_file", "rules_commands", "rules_length", "rules_navigation", "readme",
        "docs_index", "docs_links", "test_runner", "test_files", "deploy_automation",
        "deploy_smoke", "deploy_rollback", "env_example", "no_secrets", "decision_log",
        "lockfile", "commit_messages",
    }  # fmt: skip
    assert {k for k, v in result.items() if v == 4} == full
    assert result["test_gate"] == 3
    assert result["change_log"] == 0


def test_empty_repo_has_no_crash_and_no_credit():
    result = scores(repo({}, commits=()))
    credited = {k for k, v in result.items() if v}
    assert credited == {"no_secrets"}
    assert result["test_files"] is None
    assert result["lockfile"] is None


def test_every_check_cites_evidence_that_exists():
    for r in (repo(GOOD, extra_paths=("package-lock.json",)), repo({}), repo({"README.md": "x"})):
        for result in checks.run_checks(r):
            assert result.score is None or result.score == 4 or result.evidence, result.id
            assert all_valid(result.evidence, r), result


def test_long_rules_file_scores_lower():
    assert scores(repo({"CLAUDE.md": "line\n" * 350}))["rules_length"] == 2


def test_broken_links_are_quoted():
    r = repo({"docs/a/INDEX.md": "ok\n[Gone](GONE.md)\n[Web](https://example.com)\n"})
    result = checks.docs_links(r)
    assert result.score == 0
    assert result.evidence[0].line == 2


def test_rules_pointing_to_missing_docs():
    r = repo({"CLAUDE.md": "`docs/here/` `docs/gone/`", "docs/here/A.md": "x"})
    assert checks.rules_navigation(r).score == 2


def test_comment_about_rollback_does_not_count():
    r = repo({"deploy.sh": "# TODO: rollback\nrsync a b\n"})
    assert checks.deploy_rollback(r).score == 0


def test_vague_commits_are_cited_by_sha():
    r = repo({}, commits=("wip", "fix", "update", "Add login with email codes", "Add a page"))
    result = checks.commit_messages(r)
    assert result.score == 1
    assert result.evidence[0].kind is EvidenceKind.COMMIT
    assert all_valid(result.evidence, r)


def test_links_in_code_blocks_are_examples():
    r = repo({"docs/SPEC.md": "```markdown\n[API](API.md)\n```\n[Self](SPEC.md)\n"})
    assert checks.docs_links(r).score == 4


def test_command_evidence_quotes_the_command_not_a_heading():
    result = checks.rules_commands(repo({"CLAUDE.md": "## Deploy\nRun `./deploy.sh` to ship.\n"}))
    assert result.evidence[0].line == 2


def test_commands_only_mentioned_in_prose_do_not_count():
    assert checks.rules_commands(repo({"CLAUDE.md": "Please test and deploy.\n"})).score == 0


def test_bug_log_written_as_bullets():
    assert checks.change_log(repo({"docs/bugs.md": "# Bugs\n" + "- fixed it\n" * 5})).score == 4


def test_bug_log_written_as_a_table():
    table = "# Bugs\n| Date | Bug |\n|---|---|\n" + "| 2026 | broke |\n" * 3
    assert checks.change_log(repo({"docs/bugs.md": table})).score == 3


def test_a_very_short_history_is_not_judged():
    result = checks.commit_messages(repo({}, commits=["Add the payment webhook"]))
    assert result.score is None
