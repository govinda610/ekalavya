import pytest

from agentrun.log import EventLog
from agentrun.runner import StepFailed, run_plan
from fakes.tools import PLAN, Killed, World


def test_runs_the_plan_and_passes_results_on(tmp_path):
    world = World()
    results = run_plan("r1", PLAN, world.tools(), EventLog(tmp_path / "log"))
    assert results["find"] == "ada@x.org" and results["remind"] == {"message": 2}
    assert world.sent == ["ada@x.org: Meeting at 10", "ada@x.org: Starts soon"]


@pytest.mark.parametrize("moment", ["kill_before", "kill_after"])
def test_a_restart_sends_every_email_once(tmp_path, moment):
    world, keys = World(), World()
    run_plan("r1", PLAN, keys.tools(), EventLog(tmp_path / "other"))
    setattr(world, moment, keys.calls[1])  # die while sending the invitation
    with pytest.raises(Killed):
        run_plan("r1", PLAN, world.tools(), EventLog(tmp_path / "log"))
    results = run_plan("r1", PLAN, world.tools(), EventLog(tmp_path / "log"))
    assert len(world.sent) == 2, f"emails sent: {world.sent}"
    assert set(results) == {"find", "invite", "remind"}
    assert world.calls.count(keys.calls[0]) == 1, "the finished lookup ran again"


def test_a_finished_run_calls_nothing(tmp_path):
    world = World()
    first = run_plan("r1", PLAN, world.tools(), EventLog(tmp_path / "log"))
    calls = len(world.calls)
    assert run_plan("r1", PLAN, world.tools(), EventLog(tmp_path / "log")) == first
    assert len(world.calls) == calls


def test_a_failing_tool_is_tried_again_then_given_up(tmp_path):
    world = World()
    world.fail_times = 2
    assert run_plan("r1", PLAN, world.tools(), EventLog(tmp_path / "a"))["find"] == "ada@x.org"
    world = World()
    world.fail_times = 99
    for _ in range(2):  # the second run must remember that the step failed
        with pytest.raises(StepFailed):
            run_plan("r2", PLAN, world.tools(), EventLog(tmp_path / "b"), attempts=3)
    assert len(world.calls) == 3
