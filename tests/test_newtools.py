"""The consolidated spine tools: save_baseline (upserts state) + run_bash (workspace)."""

import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="eklavya-nt-")
os.environ["EKLAVYA_HOME"] = _TMP

import pytest  # noqa: E402

from eklavya import tools  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402
from eklavya.workspace import workspace_dir  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    from eklavya import config as _cfg
    if _cfg.DB_PATH.exists():
        _cfg.DB_PATH.unlink()
    init_db()
    yield
    if _cfg.DB_PATH.exists():  # and after: later test files share this home (EKLAVYA_HOME is process-wide)
        _cfg.DB_PATH.unlink()


def test_save_baseline_persists_all_kinds():
    out = tools.save_baseline(
        pillars=["Python Fundamentals", "DS&A"],
        ratings=[{"pillar": "Python Fundamentals", "axis": "syntax_recall", "level": "familiar"}],
        goals=[{"horizon": "short", "text": "interview ready", "deadline": "2 months"}],
        curriculum=[{"concept": "lists", "pillar": "Python Fundamentals"},
                    {"concept": "dicts", "prereqs": "lists"}],
    )
    assert "2 pillars" in out and "1 ratings" in out and "1 goals" in out and "2 curriculum" in out
    c = connect()
    try:
        assert c.execute("SELECT COUNT(*) n FROM pillars").fetchone()["n"] == 2
        assert c.execute("SELECT COUNT(*) n FROM goals").fetchone()["n"] == 1
        assert c.execute("SELECT COUNT(*) n FROM curriculum").fetchone()["n"] == 2
        assert c.execute("SELECT COUNT(*) n FROM ratings").fetchone()["n"] == 1
    finally:
        c.close()


def test_run_bash_runs_in_the_workspace():
    tools.run_bash("echo hi > marker.txt", "create a marker file to prove cwd")
    assert (workspace_dir() / "marker.txt").exists()


def test_run_bash_can_query_the_db():
    tools.save_baseline(goals=[{"horizon": "short", "text": "crack leetcode"}])
    out = tools.run_bash("sqlite3 eklavya.db 'SELECT text FROM goals'", "read the goals")
    assert "crack leetcode" in out


def test_run_bash_refuses_destructive():
    assert "Refused" in tools.run_bash("rm -rf ~/", "totally not malicious")


def test_check_scene_accepts_a_template_and_returns_the_normalised_spec():
    import json
    out = json.loads(tools.check_scene('{"template":"function_explorer","title":"Parabola"}'))
    assert out["ok"] and out["errors"] == [] and out["normalised_spec"]["objects"]
    assert tools.check_scene in tools.AGENT_TOOLS


def test_check_scene_reports_bad_json_and_semantic_failures_with_hints():
    import json
    bad = json.loads(tools.check_scene('{"title": "x", "objects": ['))
    assert not bad["ok"] and "cut off" in bad["errors"][0] and bad["normalised_spec"] is None
    typo = json.dumps({"title": "Wave", "params": {"amp": [0, 3, 1]},
                       "objects": [{"type": "plot", "expr": "amp*sin(freq*x)"}]})
    out = json.loads(tools.check_scene(typo))
    assert not out["ok"] and any("freq" in e for e in out["errors"])


def test_check_scene_gives_actionable_no_json_and_truncation_errors_and_tolerates_wrapping():
    import json
    cut = json.loads(tools.check_scene('```scene\n{"title": "x", "objects": [{"type": "plot", "expr": "sin(x)"},'))
    assert not cut["ok"] and "cut off" in cut["errors"][0]
    assert "no JSON object" in json.loads(tools.check_scene("just prose"))["errors"][0]
    wrapped = json.loads(tools.check_scene('Sure:\n```json\n{"template":"function_explorer", // c\n}\n```'))
    assert wrapped["ok"]


def test_check_scene_drops_a_step_show_of_a_missing_template_id_with_a_warning():
    import json
    out = json.loads(tools.check_scene(json.dumps(
        {"template": "function_explorer", "steps": [{"caption": "c", "show": ["curve"]}]})))
    assert out["ok"] and any("curve" in w for w in out["warnings"])


def test_check_scene_turns_semantic_failures_into_errors_and_hints(monkeypatch):
    import json
    from eklavya import scene_verify_semantic as sem
    from eklavya.scene_verify_checks import Finding
    monkeypatch.setattr(sem, "semantic_findings", lambda spec: [
        Finding("semantic", "x", "fail", "bars 'b' are not sorted", "sort largest first"),
        Finding("semantic", "y", "warn", "no unit", "set unit")])
    out = json.loads(tools.check_scene('{"template":"function_explorer"}'))
    assert not out["ok"] and out["errors"] == ["bars 'b' are not sorted"]
    assert out["repair_hints"] == ["sort largest first"] and "no unit" in out["warnings"]


def test_run_bash_python_is_the_apps_own_interpreter(monkeypatch):
    # An old Python first on the server's PATH (e.g. conda 3.9) must not be what the guru runs.
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    out = tools.run_bash("python3 -c 'import sys;print(sys.version_info[:2])'", "print the version")
    assert out.strip() == str(tuple(__import__("sys").version_info[:2]))


def test_starting_over_keeps_earned_ratings_and_sets_goals_aside():
    from eklavya.db import connect
    tools.record_attempt(pillar="Python Fundamentals", axis="recall", concept="dicts",
                         correct=True, confidence=3, seconds=30)
    c = connect()
    earned = c.execute("SELECT rating FROM ratings").fetchone()["rating"]
    c.close()
    tools.save_baseline(goals=[{"horizon": "short", "text": "old goal"}])
    # starting over: the old goal is dropped; the new self-reported baseline must not overwrite the earned cell...
    out = tools.save_baseline(ratings=[{"pillar": "Python Fundamentals", "axis": "recall", "level": "gap"},
                                       {"pillar": "Python Fundamentals", "axis": "debugging", "level": "familiar"}],
                              goals=[{"horizon": "short", "text": "new goal"}], drop_goals=["old goal"])
    assert "1 goals set aside" in out
    c = connect()
    try:
        rows = {r["axis"]: r["rating"] for r in c.execute("SELECT axis, rating FROM ratings")}
        assert rows["recall"] == earned            # earned through a graded attempt: kept
        assert rows["debugging"] == 1150.0         # untouched cell: baseline applies
        goals = {r["text"]: r["status"] for r in c.execute("SELECT text, status FROM goals")}
        assert goals == {"old goal": "dropped", "new goal": "active"}  # retired, not deleted
    finally:
        c.close()


def test_update_rewords_one_goal_and_reports_a_miss():
    tools.save_baseline(goals=[{"horizon": "short", "text": "FDE offer by March", "deadline": "2099-03"},
                               {"horizon": "vision", "text": "AI engineer at a lab"}])
    # reword in one call: drop the old text, add the new one (same text twice is fine: drop runs first)
    out = tools.save_baseline(drop_goals=["FDE offer by March", "no such goal"],
                              goals=[{"horizon": "short", "text": "FDE offer by May", "deadline": "2099-05"}])
    assert "1 goals set aside" in out and "'no such goal'" in out
    c = connect()
    try:
        active = {r["text"] for r in c.execute("SELECT text FROM goals WHERE status = 'active'")}
    finally:
        c.close()
    assert active == {"AI engineer at a lab", "FDE offer by May"}
    tools.save_baseline(drop_goals=["AI engineer at a lab"], goals=[{"horizon": "vision", "text": "AI engineer at a lab"}])
    c = connect()
    try:
        assert c.execute("SELECT count(*) FROM goals WHERE status = 'active' AND text = 'AI engineer at a lab'").fetchone()[0] == 1
    finally:
        c.close()


def test_onboarding_turns_see_what_is_already_saved():
    from eklavya import report
    assert "[saved onboarding" not in report.with_session_context("hi", "onboard")   # first time: nothing
    tools.save_baseline(pillars=["Python Fundamentals"], goals=[{"horizon": "short", "text": "ship the RAG demo",
                                                                  "deadline": "2099-01"}],
                        priorities=[{"pillar": "Python Fundamentals", "horizon": "now"}])
    text = report.with_session_context("hi", "onboard")
    assert '[short]: "ship the RAG demo" (by 2099-01)' in text
    assert "map, in tackle order: Python Fundamentals" in text and "Python Fundamentals: now" in text
    assert "[saved onboarding" not in report.with_session_context("hi", "practice")  # other modes: not added

    # ...except on a chat's OPENING turn: the first practice after onboarding must know the plan
    first = report.with_session_context("Start today's practice session.", "practice", first_turn=True)
    assert "Python Fundamentals: now" in first and '"ship the RAG demo"' in first


def test_a_goal_deadline_in_the_past_is_not_saved_and_the_tutor_is_told():
    out = tools.save_baseline(goals=[{"horizon": "long", "text": "Land a DS role", "deadline": "2020-09-30"},
                                     {"horizon": "short", "text": "Python basics", "deadline": "2999-01"}])
    assert "in the past or not written as YYYY-MM-DD were NOT saved" in out and "Land a DS role" in out
    c = connect()
    try:
        rows = dict(c.execute("SELECT text, deadline FROM goals").fetchall())
    finally:
        c.close()
    assert rows["Land a DS role"] is None and rows["Python basics"] == "2999-01"
