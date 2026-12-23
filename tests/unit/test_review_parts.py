import threading

import pytest

from plumbline.domain.budget import Budget, BudgetExceeded
from plumbline.domain.chunking import MAX_CHARS, chunk_file
from plumbline.domain.findings import locate
from plumbline.domain.report import code, plain
from plumbline.domain.rubric import CRITERIA
from plumbline.domain.secrets import HIDDEN, redact
from tests.helpers import repo


def test_quote_line_is_found_even_across_lines():
    r = repo({"a.md": "intro\nfirst part\n  second part\n"})
    assert locate("a.md", "first part second part", r).line == 2
    assert locate("a.md", "part", r) is None  # too short to prove anything
    assert locate("missing.md", "first part", r) is None


def test_commit_quotes():
    r = repo({}, commits=("Add login with codes",))
    sha = r.commits[0].sha
    assert locate(f"commit:{sha[:10]}", "Add login with codes", r).path == sha
    assert locate(f"commit:{'f' * 10}", "Add login with codes", r) is None


def test_chunks_cover_every_line_with_correct_numbers():
    lines = [f"line {i} " + "x" * (i % 90) for i in range(400)]
    chunks = chunk_file("a.py", "\n".join(lines))
    covered = set()
    for c in chunks:
        assert len(c.text) <= MAX_CHARS
        for offset, text in enumerate(c.text.splitlines()):
            assert lines[c.start_line - 1 + offset] == text
            covered.add(c.start_line - 1 + offset)
    assert covered == set(range(400))


def test_chunking_ends_on_awkward_input():
    assert chunk_file("a.py", "\n\n") == []
    assert len(chunk_file("a.js", "x" * 50_000)) == 1
    assert chunk_file("a.md", ("y" * 2399 + "\n") * 5)


def test_private_key_is_hidden_completely():
    key = "-----BEGIN " + "PRIVATE KEY-----\nabc123\ndef456\n-----END PRIVATE KEY-----"
    text = redact(repo({"k.pem.md": f"before\n{key}\nafter"})).files["k.pem.md"]
    assert text == f"before\n{HIDDEN}\nafter"


def test_budget_waits_for_running_calls_then_refuses():
    budget = Budget(1.0)
    budget.reserve(0.8)
    threading.Timer(0.05, budget.settle, (0.8, 0.1)).start()
    budget.reserve(0.8)  # fits only after the first call settled
    budget.settle(0.8, 0.5)
    assert budget.spent == pytest.approx(0.6)
    with pytest.raises(BudgetExceeded):
        budget.reserve(0.5)


def test_report_text_cannot_add_markup():
    assert plain("[x](http://evil) <img>\n# hi") == r"\[x\](http://evil) \<img\> \# hi"
    assert plain("run `npm_test` <b> `") == r"run `npm_test` \<b\> \`"
    assert code("a `b` c") == "``a `b` c``"


def test_every_criterion_defines_all_levels():
    assert len({c.id for c in CRITERIA}) == len(CRITERIA)
    assert all(len(c.levels) == 5 and all(c.levels) for c in CRITERIA)
