from plumbline.domain.models import Category
from plumbline.domain.progress import TOTAL, finished, steps


def states(done):
    return [s.state for s in steps(done)]


def test_starts_with_reading():
    assert states([]) == ["current", "waiting", "waiting", "waiting", "waiting"]
    assert finished([]) == 0


def test_rating_counts_each_area_once():
    done = ["read", "indexed", "checked", "tests", "tests"]  # tests was rated again
    assert states(done) == ["done", "done", "done", "current", "waiting"]
    assert "1 of 5" in steps(done)[3].title
    assert finished(done) == 4


def test_the_bar_is_never_full_before_the_report():
    done = ["read", "indexed", "checked", *(c.value for c in Category)]
    assert states(done)[-1] == "current"
    assert finished(done) == TOTAL - 1
