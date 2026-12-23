"""The test gate decides two score caps, so false positives matter most here."""

import json

import pytest

from plumbline.domain.checks import test_gate as check_gate
from tests.helpers import repo

PKG = json.dumps({"scripts": {"test": "vitest run", "verify": "npm run lint && npm test"}})


def workflow(run: str, on: str = "push", extra: str = "") -> str:
    return f"on: {on}\njobs:\n  a:\n    steps:\n      - run: {run}\n{extra}"


def gate(files):
    return check_gate(repo(files)).score


@pytest.mark.parametrize(
    ("command", "score"),
    [
        ("pytest -q", 4),
        ("uv run pytest", 4),
        ("npm test", 4),
        ("npm run verify", 4),  # reaches the tests through another script
        ("npm ci && npm test", 4),
        ("npm run lint", 0),
        ("pip install pytest", 0),
        ("uv add pytest", 0),
        ("echo run pytest later", 0),
        ("pytest || true", 0),
    ],
)
def test_ci_on_push(command, score):
    assert gate({"package.json": PKG, ".github/workflows/ci.yml": workflow(command)}) == score


def test_ci_on_demand_only_is_weaker():
    assert gate({".github/workflows/ci.yml": workflow("pytest", "workflow_dispatch")}) == 2


def test_ci_step_allowed_to_fail_is_no_gate():
    text = workflow("pytest", extra="        continue-on-error: true\n")
    assert gate({".github/workflows/ci.yml": text}) == 0


def test_broken_workflow_is_ignored():
    assert gate({".github/workflows/ci.yml": "on: [push\n  - :"}) == 0


@pytest.mark.parametrize(
    ("script", "score"),
    [
        ("#!/bin/bash\nset -euo pipefail\nnpm test\nrsync a b", 3),
        ("#!/bin/bash\nnpm test && rsync a b", 3),
        ("#!/bin/bash\nnpm test || exit 1\nrsync a b", 3),
        ("#!/bin/bash\nnpm test\nrsync a b", 0),  # a failure doesn't stop the deploy
        ("#!/bin/bash\nset -e\n# npm test\nrsync a b", 0),
        ("#!/bin/bash\nset -e\nnpm run build\ncurl -f localhost/health", 0),
    ],
)
def test_deploy_script(script, score):
    assert gate({"package.json": PKG, "scripts/deploy.sh": script}) == score


def test_npm_deploy_script_that_tests_first():
    package = json.dumps({"scripts": {"test": "jest", "deploy": "npm test && ./ship.sh"}})
    assert gate({"package.json": package}) == 3


def test_makefile_target():
    files = {
        "Makefile": "check: lint\n\tpytest\nlint:\n\truff check\n",
        ".github/workflows/ci.yml": workflow("make check"),
    }
    assert gate(files) == 4


def test_scripts_that_call_each_other_do_not_loop():
    package = json.dumps({"scripts": {"a": "npm run b", "b": "npm run a"}})
    assert gate({"package.json": package, ".github/workflows/ci.yml": workflow("npm run a")}) == 0
