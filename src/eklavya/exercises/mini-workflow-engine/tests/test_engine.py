import pytest

from flow.engine import END, Flow, FlowError
from tests.kit import adder, counting


def line(*functions, wait=()) -> Flow:
    f, names = Flow(), "abcdef"[:len(functions)]
    for name, function in zip(names, functions):
        f.step(name, function, wait=name in wait)
    for a, b in zip(names, [*names[1:], END]):
        f.edge(a, b)
    f.start("a")
    return f


@pytest.mark.concept("LangGraph: state graphs, nodes, edges, checkpointing, human-in-the-loop")
def test_steps_and_loops():
    state = {"n": 0}
    r = line(adder(), adder(5), lambda s: None).run(state)
    assert (r.state, r.status, r.path) == ({"n": 6}, "done", ["a", "b", "c"]) and state == {"n": 0}
    assert counting(4).run({"n": 0}).path == ["add"] * 4


def test_the_limit():
    r = counting(999, max_steps=10).run({"n": 0})
    assert (r.status, r.at, r.state["n"], len(r.path)) == ("limit", "add", 10, 10)


@pytest.mark.parametrize("bad", [lambda s: 1 / 0, lambda s: [1], lambda s: s.clear() or s["n"]])
def test_a_failed_step_leaves_the_state(bad):
    r = line(adder(), bad).run({"n": 0})
    assert (r.status, r.at, r.state, r.path) == ("failed", "b", {"n": 1}, ["a"]) and r.error


def test_waiting_for_a_person():
    f = line(adder(), lambda s: {"sent": s["approved"]}, wait="b")
    r = f.run({"n": 0})
    assert (r.status, r.at) == ("waiting", "b")
    r = f.resume(r, {"approved": True})
    assert r.status == "done" and r.state == {"n": 1, "approved": True, "sent": True}
    with pytest.raises(FlowError):
        f.resume(r)


def test_problems_are_found_before_running():
    f = Flow()
    with pytest.raises(FlowError):
        f.check()
    f.step("a", adder()); f.step("b", adder()); f.start("a"); f.edge("a", "nowhere")
    with pytest.raises(FlowError) as e:
        f.run({"n": 0})
    assert "nowhere" in str(e.value) and "b" in str(e.value)


@pytest.mark.concept("Designing agent systems for reliability and scale")
def test_another_process_can_continue():
    from flow.engine import Run
    saved = []
    counting(5).run({"n": 0}, on_step=lambda r: saved.append(r.save()))
    assert len(saved) == 5
    again = counting(5).resume(Run.load(saved[2]))
    assert again.status == "done" and again.state == {"n": 5} and len(again.path) == 5
