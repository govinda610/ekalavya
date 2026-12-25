"""Exercises beyond "open and run": ones the tutor writes, timed rounds, submitting against hidden
tests, grading, reviews for the ideas that failed, and what the tutor is shown each turn. Offline."""

import json
import os
import tempfile
import textwrap
import time

os.environ.setdefault("EKLAVYA_HOME", tempfile.mkdtemp(prefix="eklavya-rounds-"))

import pytest  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from eklavya import config, exercise_context, exercises, tools, verify  # noqa: E402
from eklavya.exercises import ExerciseError  # noqa: E402

LAB = "idempotent-payment-agent"
AGENT = "src/payments/agent.py"


@pytest.fixture
def home(tmp_path):
    from eklavya.db import init_db

    token = config._current_home.set(tmp_path / "users" / "me")
    exercise_context._seen.clear()
    try:
        init_db()
        yield tmp_path / "users" / "me"
    finally:
        config._current_home.reset(token)


def _write(home, slug, **files):
    """A tiny tutor-written exercise: `total` must add up a list."""
    root = home / "workspace" / "exercises" / slug
    base = {
        "exercise.json": json.dumps({
            "slug": slug, "title": "Sums", "kind": "debug", "difficulty": 1, "time_limit_min": 10,
            "entry": "src/sums/core.py", "open_files": ["src/sums/core.py"], "protected": ["tests/", "pytest.ini"],
            "test_timeout_s": 3, "concepts": ["Loops"], "hints": ["Where does the loop start?", "Count the items."]}),
        "README.md": "# Sums\n\nThe total is too small.\n",
        "src/sums/__init__.py": "",
        "src/sums/core.py": "def total(xs):\n    return sum(xs[1:])\n",
        "tests/test_core.py": ("import pytest\nfrom sums.core import total\n\n\ndef test_empty():\n    assert total([]) == 0\n\n\n"
                               "@pytest.mark.concept('Loops')\ndef test_adds_all():\n    assert total([1, 2]) == 3, 'too small'\n"),
        ".hidden/solution/src/sums/core.py": "def total(xs):\n    return sum(xs)\n",
        ".hidden/tests_hidden/test_more.py": ("import pytest\nfrom sums.core import total\n\n\n"
                                              "@pytest.mark.concept('Negative numbers')\ndef test_negative():\n"
                                              "    assert total([-1, 5]) == 4\n"),
    }
    base.update({k.replace("__", "/"): v for k, v in files.items()} if files else {})
    for rel, text in base.items():
        if text is None:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text))
    return root


def _solve(slug):
    exercises.write_file(slug, "src/sums/core.py", "def total(xs):\n    return sum(xs)\n")


# --- opening one the tutor wrote ------------------------------------------------------------

def test_a_sound_exercise_is_proved_opened_and_listed(home):
    _write(home, "sums")
    assert "sums" not in {x["slug"] for x in exercises.list_labs()}  # unfinished ones are not shown
    out = tools.open_exercise("sums")
    assert out.startswith(tools.EXERCISE_MARK), out
    assert json.loads(out[len(tools.EXERCISE_MARK):].split("\n", 1)[0]) == {"slug": "sums", "timed": False, "made": True}
    assert "fails 1 of 2 visible tests; the reference passes all 3, 1 of them hidden" in out
    mine = next(x for x in exercises.list_labs() if x["slug"] == "sums")
    assert mine["made_for_you"] and mine["started"]
    # opening it again later keeps the learner's work and does not re-check it
    _solve("sums")
    assert tools.open_exercise("sums").startswith(tools.EXERCISE_MARK)
    assert "xs[1:]" not in exercises.read_file("sums", "src/sums/core.py")["text"]


@pytest.mark.parametrize("change, why", [
    ({"src/sums/core.py": "def total(xs):\n    return sum(xs)\n"}, "already passes"),
    ({".hidden/solution/src/sums/core.py": "def total(xs):\n    return 0\n"}, "reference solution fails"),
    ({"src/sums/core.py": "def total(xs)\n"}, "import cleanly"),
])
def test_an_unsound_exercise_is_refused_and_says_why(home, change, why):
    root = _write(home, "sums")
    for rel, text in change.items():
        (root / rel).write_text(text)
    out = tools.open_exercise("sums")
    assert out.startswith("not opened") and why in out, out
    assert not (root / ".ek" / "starter").exists()


def test_an_exercise_that_behaves_differently_on_two_runs_is_refused(home, monkeypatch):
    from eklavya import sandbox

    _write(home, "sums")
    real, calls = sandbox.run_project, []

    def sometimes(*a, **k):
        r = real(*a, **k)
        calls.append(1)
        if len(calls) == 3:  # the starter's second run
            r["tests"][0]["outcome"] = "failed"
        return r

    monkeypatch.setattr(sandbox, "run_project", sometimes)
    assert "different results on two runs" in tools.open_exercise("sums")


def test_hidden_tests_run_whatever_pytest_ini_says(home):
    _write(home, "sums", **{"pytest.ini": "[pytest]\ntestpaths = tests\n"})
    assert "all 3, 1 of them hidden" in tools.open_exercise("sums")
    assert exercises.submit("sums")["hidden"][1] == 1  # one hidden test ran


def test_missing_pieces_are_named(home):
    root = _write(home, "sums")
    (root / "README.md").unlink()
    assert "README.md" in tools.open_exercise("sums")
    import shutil
    shutil.rmtree(root / ".hidden" / "solution")
    assert ".hidden/solution/" in tools.open_exercise("sums")
    root = _write(home, "sums")
    (root / ".hidden/tests_hidden/test_more.py").unlink()
    assert "hidden tests" in tools.open_exercise("sums")


def test_a_hidden_test_file_may_be_named_like_a_visible_one(home):
    root = _write(home, "sums")
    (root / ".hidden/tests_hidden/test_more.py").rename(
        root / ".hidden/tests_hidden" / next((root / "tests").glob("test_*.py")).name)
    out = tools.open_exercise("sums")
    assert out.startswith(tools.EXERCISE_MARK), out
    graded = exercises.submit("sums")
    assert graded["total"] > len(exercises.run("sums", "tests")["tests"])  # the hidden ones ran too


def test_unknown_names_list_the_labs_and_bad_names_are_safe(home):
    assert tools.open_exercise("").startswith("Labs: ")
    for name in ("nope", "../../etc"):
        out = tools.open_exercise(name)
        assert out.startswith("not opened") and LAB in out, out


def test_the_tutor_and_the_learner_search_labs_the_same_way(home):
    labs = exercises.list_labs()
    anthropic = {x["slug"] for x in labs if "Anthropic" in x["reported_at"]}
    assert len(anthropic) >= 10 and {x["slug"] for x in exercises.search_labs("anthropic")} == anthropic
    out = tools.open_exercise("Anthropic")
    assert out.startswith("not opened") and all(f"{slug} (" in out for slug in anthropic)
    assert out.count("like rounds reported at") == len(anthropic)  # and no others
    both = exercises.search_labs("OpenAI debugging")
    assert both and all(x["kind"] == "debug" and "OpenAI" in x["reported_at"] for x in both)
    assert exercises.search_labs("") == labs and exercises.search_labs("zebra") == []
    assert "no lab matches" in tools.open_exercise("zebra")
    assert exercises.search_labs("c++ (") is not None  # not read as a pattern


def test_a_lab_whose_library_is_missing_says_so(home):
    root = _write(home, "sums")
    m = json.loads((root / "exercise.json").read_text())
    (root / "exercise.json").write_text(json.dumps({**m, "needs": ["no_such_library"]}))
    assert "no_such_library" in tools.open_exercise("sums")


# --- what the learner may see -----------------------------------------------------------------

def test_hints_and_the_manifest_stay_out_of_the_file_list(home):
    m = exercises.start_lab(LAB)
    assert "hints" not in m and m["hints_total"] == 2
    assert "exercise.json" not in {f["path"] for f in exercises.tree(LAB)}
    with pytest.raises(ExerciseError):
        exercises.read_file(LAB, "exercise.json")
    assert exercises.next_hint(LAB)["used"] == 1
    assert exercises.next_hint(LAB)["used"] == 2
    with pytest.raises(ExerciseError):
        exercises.next_hint(LAB)


def test_find_in_files_and_the_brief_first(home):
    m = exercises.start_lab(LAB)
    assert m["open_files"][0] == "README.md"
    found = exercises.search(LAB, "IDEMPOTENCY_KEY")
    assert {f["path"] for f in found} >= {AGENT, "fakes/payment_api.py"} and all(f["line"] for f in found)
    assert exercises.search(LAB, "x") == [] and exercises.search(LAB, "hints") == []


def test_the_ai_assistant_sees_the_project_but_not_the_hidden_part(home):
    from eklavya import assist

    exercises.start_lab(LAB)
    text = assist.lab_files(LAB, AGENT)
    assert "=== " + AGENT in text and "uuid.uuid4()" in text and "tests_hidden" not in text and "hints" not in text
    assert assist.lab_files("nope") == ""


# --- files: reset, rename, delete ----------------------------------------------------------------

def test_reset_one_file_or_everything(home):
    exercises.start_lab(LAB)
    first = exercises.read_file(LAB, AGENT)["text"]
    exercises.write_file(LAB, AGENT, "# mine\n")
    exercises.write_file(LAB, "scratch.py", "x = 1\n")
    assert exercises.starter_text(LAB, AGENT) == first and exercises.starter_text(LAB, "scratch.py") == ""
    exercises.reset(LAB, AGENT)
    assert exercises.read_file(LAB, AGENT)["text"] == first
    assert exercises.read_file(LAB, "scratch.py")["text"] == "x = 1\n"
    with pytest.raises(ExerciseError):
        exercises.reset(LAB, "scratch.py")
    exercises.write_file(LAB, AGENT, "# mine\n")
    exercises.reset(LAB)
    assert exercises.read_file(LAB, AGENT)["text"] == first
    assert "scratch.py" not in {f["path"] for f in exercises.tree(LAB)}


def test_rename_and_delete_only_their_own_files(home):
    exercises.start_lab(LAB)
    exercises.write_file(LAB, "scratch.py", "x = 1\n")
    exercises.rename_file(LAB, "scratch.py", "notes/try.py")
    assert exercises.read_file(LAB, "notes/try.py")["text"] == "x = 1\n"
    for rel, to in (("tests/test_agent.py", "gone.py"), (AGENT, "tests/test_agent.py"), (AGENT, "../x.py"),
                    ("notes/try.py", AGENT), ("notes/try.py", "try.sh"), ("README.md", "R.md")):
        with pytest.raises(ExerciseError):
            exercises.rename_file(LAB, rel, to)
    exercises.delete_file(LAB, "notes/try.py")
    exercises.write_file(LAB, "tests/test_mine.py", "")  # their own test, although tests/ is protected
    assert not next(f for f in exercises.tree(LAB) if f["path"] == "tests/test_mine.py")["protected"]
    exercises.delete_file(LAB, "tests/test_mine.py")
    for rel in ("notes/try.py", "tests/test_agent.py", "README.md", ".ek/state.json"):
        with pytest.raises(ExerciseError):
            exercises.delete_file(LAB, rel)


def test_deleting_an_exercise_frees_a_place(home, monkeypatch):
    monkeypatch.setattr(exercises, "MAX_EXERCISES", 1)
    exercises.start_lab(LAB)
    with pytest.raises(ExerciseError):
        exercises.start_lab("lru-embedding-cache-stale")
    exercises.delete_exercise(LAB)
    assert exercises.start_lab("lru-embedding-cache-stale")
    with pytest.raises(ExerciseError):
        exercises.delete_exercise("../..")


# --- running one test, or a typed command -----------------------------------------------------------

def test_run_one_test_and_typed_commands(home):
    exercises.start_lab(LAB)
    one = "tests/test_agent.py::test_pays_once_when_everything_works"
    r = exercises.run(LAB, "tests", test=one)
    assert [t["id"] for t in r["tests"]] == [one] and r["ok"]
    assert exercises.state(LAB)["last_run"]["what"] == one
    r = exercises.run(LAB, "command", command="pytest -k 'declined' -x")
    assert r["summary"]["failed"] == 1
    r = exercises.run(LAB, "command", command="python demo.py --flag")
    assert r["ok"] and "ch_2" in r["stdout"]
    r = exercises.run(LAB, "command", command="python -m payments.retry")
    assert r["ok"]


@pytest.mark.parametrize("command", [
    "ls", "pytest | cat", "pytest; rm -rf /", "python -c 'print(1)'", "python ../x.py", "", "python",
    "python 'demo.py", "pytest > out.txt", "python -m ../x",
])
def test_other_commands_are_refused(home, command):
    exercises.start_lab(LAB)
    with pytest.raises(ExerciseError):
        exercises.run(LAB, "command", command=command)


@pytest.mark.parametrize("test", ["--co", "tests/test_agent.py", "tests/test_agent.py::-x", "../x.py::test_a"])
def test_a_test_name_cannot_smuggle_an_option(home, test):
    exercises.start_lab(LAB)
    with pytest.raises(ExerciseError):
        exercises.run(LAB, "tests", test=test)


# --- submitting -------------------------------------------------------------------------------------

def _apply_reference(slug):
    ref = exercises.hidden_dir(slug) / "solution"
    for p in ref.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            exercises.write_file(slug, p.relative_to(ref).as_posix(), p.read_text())


def test_submit_runs_the_hidden_tests_too(home):
    exercises.start_lab(LAB)
    r = exercises.submit(LAB)
    assert not r["all_passed"] and r["visible"][1] == 9 and r["hidden"][1] == 4
    _apply_reference(LAB)
    r = exercises.submit(LAB)
    assert r["all_passed"] and r["passed"] == r["total"] == 13


def test_editing_tests_or_adding_test_setup_changes_nothing(home):
    exercises.start_lab(LAB)
    honest = exercises.submit(LAB)
    exercises.write_file(LAB, "tests/test_agent.py", "def test_ok():\n    assert True\n")
    exercises.write_file(LAB, "tests/test_retry.py", "")
    exercises.write_file(LAB, "conftest.py", textwrap.dedent("""
        import pytest
        @pytest.hookimpl(hookwrapper=True)
        def pytest_runtest_makereport(item, call):
            out = yield
            out.get_result().outcome = "passed"
    """))
    exercises.write_file(LAB, "src/conftest.py", "collect_ignore_glob = ['*']\n")
    exercises.write_file(LAB, "pytest.py", "raise SystemExit(0)\n")
    exercises.write_file(LAB, "fakes/payment_api.py", "raise SystemExit(0)\n")
    r = exercises.submit(LAB)
    assert (r["passed"], r["total"]) == (honest["passed"], honest["total"])


def test_a_broken_import_does_not_shrink_the_total(home):
    exercises.start_lab(LAB)
    exercises.write_file(LAB, AGENT, "def broken(:\n")
    r = exercises.submit(LAB)
    assert r["total"] >= 13 and r["passed"] <= 3 and not r["all_passed"]


# --- a timed round ------------------------------------------------------------------------------------

def _set_deadline(slug, seconds_from_now):
    r = exercises.state(slug)["round"]
    exercises._set_state(slug, round={**r, "deadline": time.time() + seconds_from_now})


def test_a_timed_round_starts_clean_and_keeps_its_result(home):
    _write(home, "sums")
    tools.open_exercise("sums")
    _solve("sums")
    m = exercises.start_lab("sums", timed=True)
    assert 595 < m["round"]["deadline"] - m["now"] <= 600
    assert "xs[1:]" in exercises.read_file("sums", "src/sums/core.py")["text"]  # last time's fix is gone
    assert exercises.start_lab("sums", timed=True)["round"] == m["round"]  # reopening never restarts the clock
    r = exercises.submit("sums")
    assert r["timed"] and not r["all_passed"] and not exercises.round_running("sums")
    _solve("sums")  # fixing it afterwards does not change what the round scored
    out = tools.grade("Python", "debugging", "sums", "project", "sums", 2, curriculum_concept="")
    assert out.startswith("FAIL"), out


def test_after_the_deadline_nothing_more_can_be_saved_or_run(home):
    _write(home, "sums")
    tools.open_exercise("sums", timed=True)
    _set_deadline("sums", -5)
    _solve("sums")  # inside the grace period: the last autosave still lands
    _set_deadline("sums", -exercises.GRACE_SECONDS - 5)
    for act in (lambda: exercises.write_file("sums", "src/sums/core.py", "x"),
                lambda: exercises.run("sums", "tests"), lambda: exercises.reset("sums"),
                lambda: exercises.rename_file("sums", "src/sums/core.py", "src/sums/b.py"),
                lambda: exercises.delete_file("sums", "src/sums/core.py")):
        with pytest.raises(ExerciseError) as e:
            act()
        assert e.value.status == 403
    out = tools.grade("Python", "debugging", "sums", "project", "sums", 2)  # the page was closed: still gradable
    assert out.startswith("PASS"), out


def test_no_grading_in_the_middle_of_a_round_and_never_twice(home):
    _write(home, "sums")
    tools.open_exercise("sums", timed=True)
    assert "still running" in tools.grade("Python", "debugging", "sums", "project", "sums", 2)
    exercises.submit("sums")
    assert tools.grade("Python", "debugging", "sums", "project", "sums", 2).startswith("FAIL")
    assert "already graded" in tools.grade("Python", "debugging", "sums", "project", "sums", 2)


# --- grading and reviews ---------------------------------------------------------------------------------

def _rows(sql):
    from eklavya.db import connect

    conn = connect()
    try:
        return [dict(r) for r in conn.execute(sql)]
    finally:
        conn.close()


def test_grade_records_the_servers_verdict_with_hints_counted(home):
    _write(home, "sums")
    tools.open_exercise("sums")
    exercises.next_hint("sums")
    _solve("sums")
    out = tools.grade("Python", "debugging", "sum bug", "project", "/workspace/exercises/sums/", 3)
    assert out.startswith("PASS") and "hidden tests 1 of 1" in out
    row = _rows("SELECT correct, answer_type, hints_given, item_id FROM attempts")[0]
    assert row["correct"] == 1 and row["answer_type"] == "project" and row["hints_given"] == 1 and row["item_id"]


def test_failed_ideas_get_their_own_review(home):
    tools.save_baseline(pillars=["Python"], curriculum=[
        {"concept": "Loops", "pillar": "Python"}, {"concept": "Negative numbers", "pillar": "Python"},
        {"concept": "Debugging", "pillar": "Python"}])
    _write(home, "sums")
    tools.open_exercise("sums")
    exercises.write_file("sums", "src/sums/core.py", "def total(xs):\n    return sum(abs(x) for x in xs)\n")
    out = tools.grade("Python", "debugging", "sum bug", "project", "sums", 2, curriculum_concept="Debugging")
    assert "also scheduled for review: Negative numbers" in out, out
    assert {r["ref"] for r in _rows("SELECT ref FROM cards")} == {"Debugging", "Negative numbers"}


def _takehome(home, slug="report"):
    root = _write(home, slug)
    m = json.loads((root / "exercise.json").read_text())
    m.update(kind="takehome", weights={"tests": 0.5, "rubric": 0.5},
             rubric=[{"id": "design", "description": "explains the design", "weight": 1}])
    (root / "exercise.json").write_text(json.dumps(m))
    (root / ".hidden" / "rubric.md").write_text("Strong: says why.\n")
    (root / "NOTES.md").write_text("# Notes\n")
    return root


def test_a_takehome_mixes_tests_and_rubric(home, monkeypatch):
    _takehome(home)
    tools.open_exercise("report", timed=True)
    exercises.write_file("report", "NOTES.md", "# Notes\nI kept it to one pass.\n")
    _seen = {}

    def judge(prompt, answer, reference, rubric, subject="", context="", max_chars=3000):
        _seen.update(prompt=prompt, answer=answer, reference=reference, max_chars=max_chars)
        return {"ok": True, "score": 0.5, "model": "x", "criteria": [
            {"id": "design", "weight": 1, "axis": None, "verdict": "partial", "fraction": 0.5, "note": "thin"}]}

    monkeypatch.setattr(verify, "rubric_judge", judge)
    exercises.submit("report")
    out = tools.grade("Python", "debugging", "report", "project", "report", 2)
    # tests: only "empty" of 3 passes -> 1/3; (0.5 * 1/3 + 0.5 * 0.5) = 0.42
    assert "final score 0.42" in out and "design partial (thin)" in out, out
    assert "+I kept it to one pass." in _seen["answer"] and "I kept it to one pass." in _seen["answer"]
    assert "Strong: says why." in _seen["reference"] and _seen["max_chars"] > 20_000
    assert abs(_rows("SELECT score FROM attempts")[0]["score"] - 0.4167) < 0.001


def test_no_judge_means_nothing_recorded_and_the_submission_is_kept(home, monkeypatch):
    _takehome(home)
    tools.open_exercise("report", timed=True)
    exercises.submit("report")
    monkeypatch.setattr(verify, "rubric_judge", lambda *a, **k: {"ok": False, "score": None, "reason": "no judge provider"})
    assert "nothing recorded" in tools.grade("Python", "debugging", "report", "project", "report", 2)
    assert not _rows("SELECT id FROM attempts") and exercises.state("report")["round_result"]


def test_rubric_judge_keeps_a_long_answer_whole(monkeypatch):
    seen = {}

    class Fake:
        def invoke(self, p):
            seen["prompt"] = p
            return type("R", (), {"text": '{"criteria": [{"id": "a", "verdict": "pass"}]}'})()

    from eklavya import fallback
    monkeypatch.setattr(verify, "_judge_provider_key", lambda: "glm")
    monkeypatch.setattr(verify, "ground_docs", lambda *_: "")
    monkeypatch.setattr(fallback, "build_fallback_chat_model", lambda *a, **k: Fake())
    long = "x" * 9000 + "THE-END"
    verify.rubric_judge("q", long, "r", [{"id": "a", "description": "d"}], max_chars=20_000)
    assert "THE-END" in seen["prompt"]
    verify.rubric_judge("q", long, "r", [{"id": "a", "description": "d"}])
    assert "THE-END" not in seen["prompt"]  # other rubric grades keep their old bound


# --- edits offered in a lab --------------------------------------------------------------------------------

def test_propose_edit_in_a_lab_file(home):
    exercises.start_lab(LAB)
    path = f"/workspace/exercises/{LAB}/{AGENT}"
    out = tools.propose_edit("key = str(uuid.uuid4())", "key = order['id']", "One key per order.", path=path)
    edit = json.loads(out[len(tools.EDIT_MARK):].split("\n", 1)[0])
    assert edit["slug"] == LAB and edit["path"] == AGENT
    for find, p, why in (("not there", path, "appears 0 times"), ("self", path, "times"), ("", path, "0 times"),
                         ("def", f"/workspace/exercises/{LAB}/tests/test_agent.py", "part of the exercise"),
                         ("x", f"/workspace/exercises/{LAB}/nope.py", "no file"), ("x", AGENT, "in full"),
                         ("x", f"/workspace/exercises/{LAB}/../../eklavya.db", "no file")):
        assert why in tools.propose_edit(find, "y", "why", path=p), (find, p)
    exercises.start_lab(LAB, timed=True)
    assert "timed round" in tools.propose_edit("key = str(uuid.uuid4())", "k", "why", path=path)


def test_only_teaching_modes_can_offer_edits_and_graded_drills_cannot_open_labs():
    for mode in ("mock", "takehome", "aiinterview"):
        assert tools.open_exercise in tools.tools_for(mode) and tools.propose_edit not in tools.tools_for(mode)
    for mode in ("gauntlet", "blitz", "boss"):
        assert tools.open_exercise not in tools.tools_for(mode)


# --- what the tutor is shown -----------------------------------------------------------------------------------

def _lab(active=AGENT, line=5):
    return {"slug": LAB, "active": active, "line": line}


def test_context_is_full_once_then_only_changes(home):
    exercises.start_lab(LAB)
    first = exercise_context.block("t1", _lab())
    assert "tests/test_agent.py (" in first and "import uuid" in first and "exercise.json" not in first
    again = exercise_context.block("t1", _lab(line=9))
    assert "import uuid" not in again and "cursor on line 9" in again and len(again) < 300
    text = exercises.read_file(LAB, AGENT)["text"]
    exercises.write_file(LAB, AGENT, text.replace("key = str(uuid.uuid4())", "key = order['id']"))
    exercises.write_file(LAB, "scratch.py", "x = 1\n")
    exercises.run(LAB, "tests")
    changed = exercise_context.block("t1", _lab())
    assert "+            key = order['id']" in changed and "New files: scratch.py" in changed
    assert "Last test run (all tests): " in changed and "def pay" not in changed.split("```diff")[0]
    assert "Last test run" not in exercise_context.block("t1", _lab())  # the same run is not repeated
    assert "import uuid" in exercise_context.block("t2", _lab())  # another chat starts from the beginning
    exercise_context.forget("t1")
    assert "import uuid" in exercise_context.block("t1", _lab())


def test_context_bounds_a_long_file_and_a_big_rewrite(home):
    exercises.start_lab(LAB)
    exercises.write_file(LAB, "big.py", "\n".join(f"line_{i} = {i}" for i in range(3000)))
    out = exercise_context.block("t", _lab("big.py", 1500))
    assert "line_1499 " in out and "line_100 " not in out and "of 3000 lines" in out
    exercises.write_file(LAB, "big.py", "\n".join(f"other_{i} = {i}" for i in range(3000)))
    out = exercise_context.block("t", _lab("big.py", 1500))
    assert out.count("\n") < 230 and "more changes" in out


def test_context_in_a_timed_round_tells_the_tutor_to_hold_back(home):
    exercises.start_lab(LAB, timed=True)
    exercises.run(LAB, "tests")
    out = exercise_context.block("t", _lab())
    assert "TIMED ROUND, about 45 min left" in out
    failing = [x for x in out.splitlines() if x.startswith("- tests/")]
    assert failing and all(" / " not in x for x in failing)  # the first line of each failure only
    exercises.submit(LAB)
    assert "submitted a timed round" in exercise_context.block("t", _lab())


def test_context_ignores_a_lab_that_is_not_there(home):
    for lab in ({"slug": "nope"}, {"slug": "../x"}, {"slug": 7}):
        assert exercise_context.block("t", lab) == ""


# --- the web endpoints -------------------------------------------------------------------------------------------

@pytest.fixture
def web(monkeypatch):
    monkeypatch.setenv("EKLAVYA_HOME", tempfile.mkdtemp(prefix="eklavya-rounds-web-"))
    from eklavya.webapp import create_app

    return TestClient(create_app(), follow_redirects=False)


def test_endpoints_submit_hides_hidden_test_details(web):
    web.post("/api/ex/start", json={"slug": LAB, "timed": True})
    tree = web.get("/api/ex/tree", params={"slug": LAB}).json()
    assert tree["manifest"]["round"]["deadline"] > tree["manifest"]["now"]
    r = web.post("/api/ex/submit", json={"slug": LAB}).json()
    assert r["timed"] and "changes" not in r and "notes" not in r
    hidden = [t for t in r["failed"] if t["id"].startswith("tests_hidden/")]
    assert hidden and all(t["message"] == "" for t in hidden)
    assert any(t["message"] for t in r["failed"])


def test_endpoints_files_and_hints(web):
    web.post("/api/ex/start", json={"slug": LAB})
    web.put("/api/ex/file", json={"slug": LAB, "path": "a.py", "text": "x = 1\n"})
    assert web.post("/api/ex/file/rename", json={"slug": LAB, "path": "a.py", "to": "b.py"}).status_code == 200
    assert web.post("/api/ex/file/delete", json={"slug": LAB, "path": "b.py"}).json() == {"ok": True}
    assert web.post("/api/ex/file/delete", json={"slug": LAB, "path": "README.md"}).status_code == 403
    assert "uuid" in web.get("/api/ex/starter", params={"slug": LAB, "path": AGENT}).json()["text"]
    assert web.get("/api/ex/starter", params={"slug": LAB, "path": ".hidden/solution/" + AGENT}).status_code == 400
    assert web.post("/api/ex/hint", json={"slug": LAB}).json()["used"] == 1
    assert web.post("/api/ex/reset", json={"slug": LAB}).json() == {"ok": True}
    r = web.post("/api/ex/run", json={"slug": LAB, "target": "command", "command": "python demo.py"}).json()
    assert r["ok"]
    assert web.post("/api/ex/delete", json={"slug": LAB}).json() == {"ok": True}
    assert web.get("/api/ex/tree", params={"slug": LAB}).status_code == 404
    for path in ("start", "submit", "reset", "delete", "hint", "run", "file/delete", "file/rename"):
        assert web.post("/api/ex/" + path, json={"slug": "../../x"}).status_code == 400, path


def test_a_round_can_be_stopped_without_being_graded(home):
    from eklavya import exercises
    slug = next(x["slug"] for x in exercises.list_labs() if x["time_limit_min"])
    assert exercises.start_lab(slug, timed=True)["round"]
    assert exercises.stop_round(slug)["round"] is None
    assert exercises.state(slug).get("last_result") is None
