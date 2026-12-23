import pytest

from plumbline.domain.models import Category, CheckResult
from plumbline.domain.scoring import QUALITY_CRITERIA, cap, category_score, total_score

BEST = {c: 4 for names in QUALITY_CRITERIA.values() for c in names}


def check(check_id, category, score):
    return CheckResult(check_id, category, score, "")


def test_no_rules_file_is_zero_whatever_the_model_says():
    facts = [check("rules_file", Category.PROJECT_RULES, 0)]
    assert category_score(Category.PROJECT_RULES, facts, BEST) == 0


@pytest.mark.parametrize(("gate", "tests", "deploy"), [(4, 4, 4), (3, 3, 3), (2, 2, 3), (0, 2, 3)])
def test_gate_caps(gate, tests, deploy):
    facts = [check("test_gate", Category.TESTS, gate)]
    assert cap(Category.TESTS, facts) == tests
    assert cap(Category.DEPLOY_SAFETY, facts) == deploy


def test_committed_secret_caps_deploy_safety():
    facts = [check("no_secrets", Category.DEPLOY_SAFETY, 0), check("test_gate", Category.TESTS, 4)]
    assert cap(Category.DEPLOY_SAFETY, facts) == 1


def test_checks_that_do_not_apply_are_left_out():
    facts = [
        check("lockfile", Category.CHANGE_HISTORY, None),
        check("decision_log", Category.CHANGE_HISTORY, 2),
    ]
    assert category_score(Category.CHANGE_HISTORY, facts, {"history_quality": 3}) == 3  # 2.5 up


@pytest.mark.parametrize("ratings", [{}, {"history_quality": 5}])
def test_missing_or_impossible_ratings_are_refused(ratings):
    with pytest.raises(ValueError):
        category_score(Category.CHANGE_HISTORY, [], ratings)


def test_total():
    assert total_score(dict.fromkeys(Category, 4)) == 100
    assert total_score({**dict.fromkeys(Category, 4), Category.TESTS: 2}) == 90
    with pytest.raises(ValueError):
        total_score({Category.TESTS: 4})
