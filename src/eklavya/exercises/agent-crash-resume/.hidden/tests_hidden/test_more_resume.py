import pytest

from agentrun.log import EventLog
from agentrun.runner import run_plan, StepFailed
from fakes.tools import PLAN, Killed, World


def test_dying_at_every_step_in_turn(tmp_path):
    keys = World()
    run_plan("r", PLAN, keys.tools(), EventLog(tmp_path / "k"))
    for moment in ("kill_before", "kill_after"):
        world, log = World(), EventLog(tmp_path / moment)
        for key in keys.calls:
            setattr(world, moment, key)
            with pytest.raises(Killed):
                run_plan("r", PLAN, world.tools(), log)
        assert len(run_plan("r", PLAN, world.tools(), log)) == 3 and len(world.sent) == 2


def test_two_runs_do_not_share_keys(tmp_path):
    world = World()
    run_plan("a", PLAN, world.tools(), EventLog(tmp_path / "a"))
    run_plan("b", PLAN, world.tools(), EventLog(tmp_path / "b"))
    assert len(world.sent) == 4


def test_tries_before_a_restart_count(tmp_path):
    keys, world, log = World(), World(), EventLog(tmp_path / "log")
    run_plan("r", PLAN, keys.tools(), EventLog(tmp_path / "k"))
    for _ in range(3):
        world.kill_before = keys.calls[0]
        with pytest.raises(Killed):
            run_plan("r", PLAN, world.tools(), log, attempts=3)
    with pytest.raises(StepFailed):
        run_plan("r", PLAN, world.tools(), log, attempts=3)


def test_falsy_results_count_as_finished(tmp_path):
    calls = []
    plan = [{"name": "a", "tool": "t", "args": {}}, {"name": "b", "tool": "t", "args": {"x": "$a"}}]

    def tool(key, x="start"):
        calls.append(x)
        return None

    for _ in range(2):
        assert run_plan("r", plan, {"t": tool}, EventLog(tmp_path / "log")) == {"a": None, "b": None}
    assert calls == ["start", None]
