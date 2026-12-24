"""Migrations reach the live database while the old version still runs, and a rollback
doesn't undo them. So they may only add things. See docs/aws/DEPLOYMENT.md."""

import re
from importlib.resources import files

import pytest

MIGRATIONS = files("plumbline.store") / "migrations"
REMOVES = re.compile(
    r"\b(DROP|RENAME|TRUNCATE|DELETE\s+FROM|SET\s+NOT\s+NULL|ALTER\s+COLUMN\s+\S+\s+(SET\s+DATA\s+)?TYPE)\b",
    re.I,
)
NEW_REQUIRED = re.compile(r"ADD\s+COLUMN(?=[^,;]*NOT\s+NULL)(?![^,;]*DEFAULT)", re.I)
ALLOWED = "-- removes on purpose:"  # followed by the reason, once no live version uses it


def problem(text):
    if ALLOWED in text:
        return None
    sql = re.sub(r"--.*", "", text)
    return REMOVES.search(sql) or NEW_REQUIRED.search(sql)


@pytest.mark.parametrize("name", sorted(f.name for f in MIGRATIONS.iterdir()))
def test_migrations_only_add(name):
    assert not problem((MIGRATIONS / name).read_text())


@pytest.mark.parametrize(
    "sql",
    [
        "ALTER TABLE runs DROP COLUMN x",
        "ALTER TABLE runs RENAME COLUMN x TO y",
        "ALTER TABLE runs ALTER COLUMN x TYPE int",
        "ALTER TABLE runs ALTER COLUMN x SET NOT NULL",
        "ALTER TABLE runs ADD COLUMN x int NOT NULL",
    ],
)
def test_breaking_changes_are_caught(sql):
    assert problem(sql)
    assert not problem(f"{ALLOWED} unused since the last release\n{sql}")


def test_a_required_column_with_a_default_is_fine():
    assert not problem("ALTER TABLE runs ADD COLUMN x int NOT NULL DEFAULT 0")
