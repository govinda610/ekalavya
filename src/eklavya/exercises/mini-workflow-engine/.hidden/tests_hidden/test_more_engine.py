import pytest

from flow.engine import END, Flow, FlowError, Run
from tests.kit import adder, counting


def problems(build):
    f = Flow()
    for name in "abc":
        f.step(name, adder())
    build(f)
    with pytest.raises(FlowError) as e:
        f.check()
    return str(e.value)


def test_each_kind_of_problem():
    def ok(f):
        f.start("a"); f.edge("a", "b"); f.edge("b", "c")
    assert "c" in problems(ok)
    assert "a" in problems(lambda f: (ok(f), f.edge("c", END), f.edge("a", "c")))
    assert "c" in problems(lambda f: (f.start("a"), f.edge("a", "b"), f.edge("b", END), f.edge("c", END)))
    assert "b" in problems(lambda f: (f.start("a"), f.edge("b", "c"), f.edge("c", "b"),
                                      f.branch("a", lambda s: "x", {"x": "b", "y": END})))
    assert "ghost" in problems(lambda f: (ok(f), f.edge("c", END), f.edge("ghost", "a")))


def test_a_failed_run_can_be_repaired():
    f = Flow()
    f.step("a", lambda s: {"x": 10 / s["d"]}); f.edge("a", END); f.start("a")
    r = f.run({"d": 0})
    assert r.status == "failed" and f.resume(r, {"d": 5}).state == {"d": 5, "x": 2.0}


def test_an_unknown_branch_or_a_broken_choice_fails_the_step():
    for choose in (lambda s: "other", lambda s: s["missing"]):
        f = Flow()
        f.step("a", adder()); f.branch("a", choose, {"x": END}); f.start("a")
        r = f.run({"n": 0})
        assert (r.status, r.at, r.state) == ("failed", "a", {"n": 0})


def test_steps_cannot_reach_into_the_state():
    f = Flow()
    f.step("a", lambda s: s["items"].append(1)); f.edge("a", END); f.start("a")
    assert f.run({"items": []}).state == {"items": []}


def test_resuming_a_limit_and_a_round_trip():
    f = counting(15, max_steps=10)
    r = f.run({"n": 0})
    assert Run.load(r.save()) == r and f.resume(r).status == "done"


def test_the_limit_is_not_hit_by_ending_exactly_there():
    assert counting(10, max_steps=10).run({"n": 0}).status == "done"


def test_a_waiting_step_in_a_loop_waits_every_time():
    f = Flow()
    f.step("ask", adder(), wait=True)
    f.branch("ask", lambda s: "again" if s["n"] < 2 else "stop", {"again": "ask", "stop": END}); f.start("ask")
    r = f.resume(f.run({"n": 0}))
    assert r.status == "waiting" and f.resume(r).status == "done"
