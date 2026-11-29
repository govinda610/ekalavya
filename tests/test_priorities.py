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


def test_reordering_keeps_the_reason_and_moving_horizon_clears_it():
    priorities.save_priorities([{"pillar": "Calculus", "horizon": "now", "note": "week 1 of the core"}])
    priorities.save_priorities([{"pillar": "Calculus", "horizon": "now", "rank": 3}])  # ↑/↓ from the page
    assert next(p for p in priorities.list_priorities() if p["name"] == "Calculus")["note"] == "week 1 of the core"
    priorities.save_priorities([{"pillar": "Calculus", "horizon": "later"}])
    assert next(p for p in priorities.list_priorities() if p["name"] == "Calculus")["note"] == ""


def test_forest_puts_the_learner_on_their_first_now_grove_not_the_last_touched_one():
    from eklavya import report
    tools.add_curriculum("loops", pillar="Python Fundamentals")
    tools.add_curriculum("limits", pillar="Calculus")
    tools.record_attempt("Calculus", "recall", "limits", 2, True)  # practised most recently
    priorities.save_priorities([{"pillar": "Python Fundamentals", "horizon": "now"},
                                {"pillar": "Calculus", "horizon": "later"}])
    assert report.forest_map()["active"] == "Python Fundamentals"
