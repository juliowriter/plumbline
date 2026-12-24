import json

import pytest

from plumbline.domain.models import Category
from plumbline.domain.rubric import CATEGORY_LEVELS
from plumbline.evaluation import cases, metrics, report, sheet


def scores(value):
    return dict.fromkeys(metrics.CATEGORIES, value)


def case(alias, value, **extra):
    base = {"alias": alias, "group": "tuning", "scores": scores(value), "evidence": 10,
            "valid": 10, "cost_usd": 0.2, "seconds": 20.0}  # fmt: skip
    return {**base, **extra}


def test_agreement_counts_and_compares_with_a_constant_guess():
    a = metrics.agreement([(0, 1), (2, 2), (4, 2), (3, 4)])
    assert (a.within_one, a.exact, a.average_difference) == (0.75, 0.25, 0.0)
    assert a.best_constant == 0.75  # always answering 3 is within one of 2, 3 and 4
    assert metrics.agreement([]).cells == 0


def test_scores_must_be_complete():
    assert metrics.complete(scores(0))
    assert not metrics.complete({**scores(0), "tests": 5})
    assert not metrics.complete({"tests": 1})
    assert not metrics.complete(None)


def test_summary_leaves_failures_out_but_reports_them():
    hand = {"a": scores(4), "b": scores(1), "c": scores(1)}
    found = metrics.summarize(
        [case("a", 3), case("b", 1, group="held_out", valid=9), {"alias": "c", "error": "x"}], hand
    )
    assert found["failed"] == 1
    assert found["groups"]["tuning"]["exact"] == 0
    assert found["groups"]["held_out"]["exact"] == 1
    assert found["evidence_valid"] == 0.95


def test_gate():
    hand = {"a": scores(4)}
    good = metrics.summarize([case("a", 4)], hand)
    assert metrics.gate(good, good, 0.05) == []
    assert metrics.gate(metrics.summarize([case("a", 2)], hand), good, 0.05)
    assert metrics.gate(metrics.summarize([case("a", 4, valid=9)], hand), good, 0.05)
    assert metrics.gate(metrics.summarize([{"alias": "a", "error": "x"}], hand), good, 0.05)


def test_hit_rate():
    assert metrics.hit_rate([1, 3, None, 5]) == {
        "questions": 4, "top_1": 0.25, "top_3": 0.5, "top_5": 0.75
    }  # fmt: skip


@pytest.fixture
def golden(tmp_path, monkeypatch):
    public = [{"alias": a, "repo": f"o/{a}", "sha": "s", "group": "tuning"} for a in "ab"]
    (tmp_path / "golden.json").write_text(json.dumps(public))
    monkeypatch.setattr(cases, "PUBLIC", tmp_path / "golden.json")
    for name in ("PRIVATE", "SCORES", "FACTS"):
        monkeypatch.setattr(cases, name, tmp_path / "local" / f"{name}.json")
    return tmp_path


def test_nothing_runs_before_every_repository_is_scored(golden, monkeypatch):
    monkeypatch.setattr(report, "_run", lambda *_: pytest.fail("ran too early"))
    cases.write_json(cases.SCORES, {"a": scores(2)})
    with pytest.raises(SystemExit, match="1 repositories have no hand scores"):
        report.reviews("tuning", ["x"])


def test_scoring_saves_goes_back_and_resumes(golden, monkeypatch, capsys):
    fact = {"files": 1, "kinds": [["py", 1]], "commits": 1, "last_change": "2026-01-01",
            "top": ["a.py"], "markdown": 0, sheet.RULES: [], "names with test": [],
            "names with deploy or workflow": []}  # fmt: skip
    monkeypatch.setattr(sheet, "prepare", lambda todo: {c.alias: fact for c in todo})
    monkeypatch.setattr("sys.argv", ["sheet"])

    def answer(*keys):
        left = iter(keys)
        monkeypatch.setattr("builtins.input", lambda _: next(left))
        sheet.main()
        return cases.read_json(cases.SCORES)

    saved = answer("3", "9", "2", "b", "1", "q")  # 9 is refused; b corrects the second answer
    assert saved["a"] == {"project_rules": 3, "documentation": 1}
    saved = answer("", "", "0", "0", "0", "4", "4", "4", "4", "4")
    assert saved["a"] == {**scores(0), "project_rules": 3, "documentation": 1}
    assert saved["b"] == scores(4)
    assert "All repositories are scored" in capsys.readouterr().out


def test_every_category_defines_all_scores():
    assert set(CATEGORY_LEVELS) == set(Category)
    assert all(len(levels) == 5 for levels in CATEGORY_LEVELS.values())


def test_private_repositories_are_never_listed_in_git():
    listed = json.loads(cases.PUBLIC.read_text()) if cases.PUBLIC.exists() else []
    assert all("private" not in c for c in listed)


def test_gate_stops_on_worse_scores_and_missing_results(golden, monkeypatch):
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)  # set when this runs on GitHub
    monkeypatch.setattr(report, "GATE_REPOS", ("a", "b"))
    monkeypatch.setattr(report, "RESULTS", golden)
    monkeypatch.setattr(report, "BASELINE", golden / "baseline.json")
    good = [case("a", 3), case("b", 3)]
    saved = {"cases": [{**c, "hand": scores(3)} for c in good]}
    cases.write_json(golden / "reviews-tuning.json", saved)
    report.baseline()
    monkeypatch.setattr(report, "_run", lambda *_: good)
    report.gate(["x"])
    for bad in ([case("a", 1), case("b", 3)], [case("a", 3)]):
        monkeypatch.setattr(report, "_run", lambda *_, bad=bad: bad)
        with pytest.raises(SystemExit, match="got worse"):
            report.gate(["x"])

    monkeypatch.setenv("GITHUB_REPOSITORY", "o/plumbline")
    own = {"alias": "plumbline", "group": "own", "scores": scores(4)}
    monkeypatch.setattr(report, "_run", lambda *_: [*good, {**own, "total": 95}])
    report.gate(["x"])
    for low in ({**own, "total": 85}, {**own, "error": "x"}):
        monkeypatch.setattr(report, "_run", lambda *_, low=low: [*good, low])
        with pytest.raises(SystemExit, match="below 90"):
            report.gate(["x"])
