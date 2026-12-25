"""Learner priorities: additive table, parallel "now" pillars, dependency warnings, and practice
drawing from what the learner chose instead of newly seeded, untouched tracks."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-prio-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import priorities, tools  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    from eklavya import config
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    tools.save_baseline(pillars=["Python Fundamentals", {"name": "Calculus", "prereq_pillars": []},
                                 {"name": "Probability", "prereq_pillars": ["Calculus"]}],
                        ratings=[{"pillar": "Python Fundamentals", "axis": "debugging", "level": "familiar"},
                                 {"pillar": "Calculus", "axis": "recall", "level": "unknown", "subject": "maths"},
                                 {"pillar": "Probability", "axis": "recall", "level": "unknown", "subject": "maths"}])
    yield


def _weak_pillars():
    out = tools.suggest_focus(30)
    return out


def test_no_priorities_means_nothing_changes_in_the_list():
    assert all(p["horizon"] is None for p in priorities.list_priorities())
    assert priorities.summary_line() == ""


def test_several_pillars_can_be_now_at_once():
    priorities.save_priorities([{"pillar": "Python Fundamentals", "horizon": "now"},
                                {"pillar": "Calculus", "horizon": "now"}])
    now = [p["name"] for p in priorities.list_priorities() if p["horizon"] == "now"]
    assert set(now) == {"Python Fundamentals", "Calculus"}
    assert "Now: " in priorities.summary_line()


def test_moving_ahead_of_a_prerequisite_warns():
    priorities.save_priorities([{"pillar": "Probability", "horizon": "now"},
                                {"pillar": "Calculus", "horizon": "later"}])
    prob = next(p for p in priorities.list_priorities() if p["name"] == "Probability")
    assert prob["warnings"] and "Calculus" in prob["warnings"][0]


def test_a_reason_that_names_the_prerequisite_silences_the_warning():
    priorities.save_priorities([{"pillar": "Probability", "horizon": "now",
                                 "note": "Starts before Calculus on purpose."},
                                {"pillar": "Calculus", "horizon": "later"}])
    prob = next(p for p in priorities.list_priorities() if p["name"] == "Probability")
    assert prob["warnings"] == []


def test_unknown_pillar_or_horizon_is_rejected():
    with pytest.raises(ValueError):
        priorities.save_priorities([{"pillar": "Nope", "horizon": "now"}])
    with pytest.raises(ValueError):
        priorities.save_priorities([{"pillar": "Calculus", "horizon": "someday"}])


def test_none_clears_a_priority():
    priorities.save_priorities([{"pillar": "Calculus", "horizon": "now"}])
    priorities.save_priorities([{"pillar": "Calculus", "horizon": "none"}])
    assert next(p for p in priorities.list_priorities() if p["name"] == "Calculus")["horizon"] is None


def test_practice_draws_from_now_pillars():
    priorities.save_priorities([{"pillar": "Calculus", "horizon": "now"}])
    out = tools.suggest_focus(30)
    assert "Calculus" in out and "Python Fundamentals /" not in out


def test_untouched_new_tracks_do_not_take_over_practice():
    # Python was practised (has rating history); the new maths pillars were only seeded.
    conn = connect()
    conn.execute("INSERT INTO rating_history(pillar, axis, subject, old_rating, new_rating) "
                 "VALUES('Python Fundamentals','debugging','coding',1150,1160)")
    conn.commit()
    conn.close()
    out = tools.suggest_focus(30)
    assert "Python Fundamentals" in out and "Calculus /" not in out and "Probability /" not in out


def test_save_baseline_can_set_priorities():
    out = tools.save_baseline(priorities='[{"pillar": "Calculus", "horizon": "next"}]')
    assert "1 priorities" in out
    assert next(p for p in priorities.list_priorities() if p["name"] == "Calculus")["horizon"] == "next"


def test_api_round_trip():
    from starlette.testclient import TestClient

    from eklavya.webapp import create_app
    c = TestClient(create_app())
    r = c.post("/api/priorities", json={"items": [{"pillar": "Calculus", "horizon": "now"}]})
    assert r.status_code == 200
    assert any(p["name"] == "Calculus" and p["horizon"] == "now" for p in c.get("/api/priorities").json()["pillars"])
    assert c.post("/api/priorities", json={"items": [{"pillar": "Nope", "horizon": "now"}]}).status_code == 400


def test_vision_is_a_goal_horizon_and_comes_first():
    """The learner's vision (where they want to be, what they want to build) is stored like a goal
    and leads the list, so priorities are worked out from it as well as the dated goals."""
    from starlette.testclient import TestClient

    from eklavya.webapp import create_app
    tools.save_baseline(goals=[{"horizon": "short", "text": "Interview-ready Python"},
                               {"horizon": "vision", "text": "Senior researcher at a frontier lab"}])
    assert tools.list_goals().splitlines()[0].startswith("- [vision]")
    goals = TestClient(create_app()).get("/api/priorities").json()["goals"]
    assert [g["horizon"] for g in goals] == ["vision", "short"]
    assert "must be one of" in tools.add_goal("dream", "x")


def test_priority_prompt_uses_the_vision():
    from eklavya.prompts import TEACHING_PRINCIPLES
    rule = TEACHING_PRINCIPLES.split("PRIORITIES COME FROM")[1][:700].lower()
    assert "vision" in rule


def test_moving_a_topic_never_loses_its_reason():
    priorities.save_priorities([{"pillar": "Calculus", "horizon": "now", "note": "week 1 of the core"}])
    priorities.save_priorities([{"pillar": "Calculus", "horizon": "now", "rank": 3}])  # ↑/↓ from the page
    assert next(p for p in priorities.list_priorities() if p["name"] == "Calculus")["note"] == "week 1 of the core"
    for horizon, note in (("later", "(from Now) week 1 of the core"), ("next", "(from Later) week 1 of the core")):
        priorities.save_priorities([{"pillar": "Calculus", "horizon": horizon}])
        assert next(p for p in priorities.list_priorities() if p["name"] == "Calculus")["note"] == note


def test_one_topic_moved_goes_to_the_end_of_its_new_list():
    names = [p["name"] for p in priorities.list_priorities()][:3]
    priorities.save_priorities([{"pillar": n, "horizon": "next"} for n in names[:2]])
    priorities.save_priorities([{"pillar": names[2], "horizon": "next"}])
    ranked = sorted((p for p in priorities.list_priorities() if p["horizon"] == "next"), key=lambda p: p["rank"])
    assert [p["name"] for p in ranked][-3:] == names


def test_forest_puts_the_learner_on_their_first_now_grove_not_the_last_touched_one():
    from eklavya import report
    tools.add_curriculum("loops", pillar="Python Fundamentals")
    tools.add_curriculum("limits", pillar="Calculus")
    tools.record_attempt("Calculus", "recall", "limits", 2, True)  # practised most recently
    priorities.save_priorities([{"pillar": "Python Fundamentals", "horizon": "now"},
                                {"pillar": "Calculus", "horizon": "later"}])
    assert report.forest_map()["active"] == "Python Fundamentals"


def test_saved_block_flags_passed_dates_and_missing_vision_and_priorities():
    from eklavya import report
    tools.save_baseline(goals=[{"horizon": "short", "text": "Clear the Python screen", "deadline": "2099-01-31"}])
    conn = connect()
    conn.execute("INSERT INTO goals(horizon, text, deadline) VALUES('adhoc', 'Old interview', '2020-10-30')")
    conn.execute("INSERT INTO goals(horizon, text, deadline) VALUES('short', 'Month goal', '2020-11')")
    conn.commit()
    conn.close()
    block = report.saved_onboarding_block()
    assert '"Old interview" (by 2020-10-30 — that date has passed)' in block
    assert '"Month goal" (by 2020-11 — that date has passed)' in block
    assert '"Clear the Python screen" (by 2099-01-31)' in block
    assert "- vision: none saved yet" in block
    assert "- priorities: none set yet" in block


def test_saved_block_is_quiet_when_vision_and_priorities_are_set():
    from eklavya import report
    tools.save_baseline(goals=[{"horizon": "vision", "text": "Research at a frontier lab"}],
                        priorities=[{"pillar": "Python Fundamentals", "horizon": "now"}])
    block = report.saved_onboarding_block()
    assert "none saved yet" not in block and "none set yet" not in block
    assert "priorities: Python Fundamentals: now" in block


def test_now_topics_take_turns_a_few_each_day():
    from datetime import date

    from eklavya import settings

    tools.save_baseline(pillars=["DSA", "LLM Internals"])
    priorities.save_priorities([{"pillar": n, "horizon": "now", "rank": i} for i, n in
                                enumerate(["Python Fundamentals", "DSA", "Probability", "LLM Internals"])])
    settings.update(daily_topics=2)
    d1, d2 = date(2026, 12, 22), date(2026, 12, 23)
    one, two = priorities.todays_focus(d1), priorities.todays_focus(d2)
    assert len(one) == 2 and len(two) == 2
    # evenly spaced through the list: each day pairs one from the first half with one from the second
    names = ["Python Fundamentals", "DSA", "Probability", "LLM Internals"]
    assert abs(names.index(one[0]) - names.index(one[1])) == 2
    assert set(one) | set(two) == set(names)               # two days cover every Now topic
    assert one != two
    settings.update(daily_topics=0)                          # off: every Now topic leads every day
    assert priorities.todays_focus(d1) == []
    settings.update(daily_topics=4)                          # as many as there are: nothing to rotate
    assert priorities.todays_focus(d1) == []
    settings.update(daily_topics=9)                          # out of range: ignored
    assert settings.get_all()["daily_topics"] == 4


def test_summary_line_names_todays_focus():
    from eklavya import settings

    tools.save_baseline(pillars=["DSA", "LLM Internals"])
    priorities.save_priorities([{"pillar": n, "horizon": "now", "rank": i} for i, n in
                                enumerate(["Python Fundamentals", "DSA", "Probability", "LLM Internals"])])
    settings.update(daily_topics=2)
    line = priorities.summary_line()
    assert "Today's focus" in line and all(t in line for t in priorities.todays_focus())
    assert "Today's focus" in tools.suggest_focus(30)


def test_summary_line_lists_each_horizon_in_the_learners_order():
    priorities.save_priorities([{"pillar": "Probability", "horizon": "now", "rank": 0},
                                {"pillar": "Python Fundamentals", "horizon": "now", "rank": 1}])
    assert "Now: Probability, Python Fundamentals" in priorities.summary_line()
