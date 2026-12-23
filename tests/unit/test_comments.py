import pytest

from plumbline.domain import checks, comments
from plumbline.domain.evidence import all_valid
from tests.helpers import repo

NOTE = "Calculates the price of an order with its discounts"


def score(name, files):
    r = repo(files)
    found = next(c for c in checks.run_checks(r) if c.id == name)
    assert all_valid(found.evidence, r), found
    return found.score


def sources(count, commented):
    return {
        f"src/m{i}/f{i}.ts": (f"// {NOTE} number {'abcdefgh'[i] * 3}\n" if i < commented else "")
        + "export const a = 1\n"
        for i in range(count)
    }


@pytest.mark.parametrize(
    "path,text",
    [
        ("a.ts", f"// {NOTE}\nexport const a = 1\n"),
        ("a.ts", f"'use client'\nimport {{ x }} from 'y'\n\n/** {NOTE} */\nexport const a = 1\n"),
        ("a.py", f'#!/usr/bin/env python\n"""{NOTE}."""\nimport os\n'),
        ("a.php", f"<?php\n\nnamespace App;\n\nuse X\\Y;\n\n/**\n * {NOTE}\n */\nclass A {{}}\n"),
        (
            "A.java",
            f"/* Copyright 2017 Ana */\npackage a;\nimport b.C;\n/**\n * {NOTE}\n */\nclass A {{}}\n",
        ),
    ],
)
def test_notes_that_describe_a_file(path, text):
    found = comments.commented(repo({path: text}))
    assert found.files == (path,)
    assert NOTE in found.example.quote


@pytest.mark.parametrize(
    "text",
    [
        "/* Copyright 2017 Ana. Permission is hereby granted, free of charge, to you */\nx()\n",
        "/* eslint-disable no-console, no-alert, no-undef */\nx()\n",
        "// main file\nx()\n",
        f"const a = 1\n// {NOTE}\n",
        "/**\n * @param string $one the first of the list\n * @return int the sum of all\n */\n",
        "/* never closed",
    ],
)
def test_comments_that_describe_nothing(text):
    assert comments.commented(repo({"a.ts": text})).files == ()


def test_a_framework_stub_repeated_in_many_files_does_not_count():
    files = {f"db/{i}.php": f"<?php\n/** {NOTE} */\nclass A{i} {{}}\n" for i in range(4)}
    assert comments.commented(repo(files)).files == ()


def test_comments_earn_at_most_half():
    assert score("docs_folder", sources(8, 8)) == 2
    assert score("docs_folder", sources(8, 3)) == 1
    assert score("docs_folder", sources(8, 1)) == 0
    assert score("docs_folder", {"a.ts": f"// {NOTE}\n"}) == 0  # too few files to tell


def test_comments_never_lower_a_score():
    pages = {f"docs/{i}.md": "x\n" for i in range(12)} | {"docs/INDEX.md": "x\n"}
    assert score("docs_folder", {**pages, **sources(8, 8)}) == 4
    assert score("docs_index", {**pages, **sources(8, 8)}) == 4


def test_a_map_in_the_rules_leads_to_commented_files():
    files = sources(8, 8)
    assert score("docs_index", files) == 0
    everything = "".join(f"- `src/m{i}/`: part {i}\n" for i in range(8))
    assert score("docs_index", {**files, "CLAUDE.md": everything}) == 4
    assert score("docs_index", {**files, "CLAUDE.md": "Code is in `src/`.\n"}) == 0
    assert score("docs_index", {**sources(8, 0), "CLAUDE.md": everything}) == 0


def test_a_documentation_generator_leads_to_commented_files():
    assert score("docs_index", {**sources(8, 8), "typedoc.json": "{}"}) == 4
