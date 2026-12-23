import pytest

from evalgate.compare import compare
from tests.kit import level, run


def test_no_change_is_fine():
    r = compare(run(level(100, 0.8)), run(level(100, 0.8)))
    assert (r.difference, r.interval, r.verdict, r.p_value) == (0, (0, 0), "fine", 1)


@pytest.mark.concept("Statistical inference: estimation, confidence intervals, hypothesis testing")
def test_a_clear_drop():
    r = compare(run(level(200, 0.9)), run(level(200, 0.7)))
    assert r.difference == pytest.approx(-0.2) and r.interval[0] < -0.2 < r.interval[1] < -0.1
    assert r.verdict == "worse" and r.p_value < 0.01


def test_a_small_drop_is_unclear():
    r = compare(run(level(60, 0.9)), run(level(60, 0.85)))
    assert r.verdict == "unclear" and r.p_value > 0.05


@pytest.mark.concept("F2.2 Permutation tests and nonparametric methods")
def test_repetitions_are_not_more_questions():
    old, new = {"a": [1.0] * 50, "b": [1.0] * 50, "c": [0.0] * 50}, {"a": [0.0] * 50, "b": [1.0] * 50, "c": [0.0] * 50}
    r = compare(run(old), run(new))
    assert r.verdict == "unclear" and r.p_value > 0.3, "three questions cannot prove anything, however often they are repeated"


def test_flaky_and_unmatched():
    r = compare(run({"a": [1.0, 0.0], "b": 1.0, "x": 1.0}), run({"a": 1.0, "b": [0.8, 0.6], "y": 1.0}))
    assert r.flaky == ["a"] and r.unmatched == ["x", "y"]


@pytest.mark.concept("Evals engineering: offline golden sets, LLM-as-judge, agentic trajectory evals, regression gates, contamination avoidance")
def test_a_drop_that_hides_in_one_category():
    kind = lambda q: "refunds" if q < "q010" else "other"
    old, new = level(200, 1.0), level(200, 1.0)
    for i in range(3):
        new[f"q00{i}"] = 0.0
    r = compare(run(old, kind), run(new, kind))
    assert r.verdict != "worse" and r.categories["refunds"] == pytest.approx(-0.3) and r.hidden_drop == ["refunds"]


def test_bad_input():
    good = run({"a": 1.0})
    for bad in (good + good, run({"a": 1.5}), run({"a": []}), run({"b": 1.0}), []):
        with pytest.raises(ValueError):
            compare(good, bad)
