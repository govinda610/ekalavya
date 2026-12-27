"""Online tests: the question bank, choosing, the clock, what each format tells, scoring and the report."""

import json
import random

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from eklavya import cli, online_test as ot, sandbox, test_bank as bank, webapp
from eklavya.db import connect, init_db

CODE = [s for s in bank.slugs() if not bank.is_sql(bank.problem(s))]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    init_db()
    return tmp_path


@pytest.fixture
def graded(monkeypatch):
    """No sandbox: an answer is the list of hidden cases it passes, written as `+++-`, repeated to the end."""
    seen = []

    def check(p, answer, cases, how):
        seen.append(answer)
        marks = answer.strip() or "-"
        return [{"ok": marks[min(i, len(marks) - 1)] == "+", "got": [] if not bank.is_sql(p) else {"columns": [], "rows": []},
                 "error": "", "stdout": "", "timed_out": False, "seconds": 0.1} for i, _ in enumerate(cases)], ""
    monkeypatch.setattr(bank, "check", check)
    return seen


def coding(t):
    return [q for q in t["questions"] if q["kind"] != "quiz"]


def past_deadline(test_id):
    conn = connect()
    conn.execute("UPDATE online_tests SET deadline = started_at - 100 WHERE id = ?", (test_id,))
    conn.commit()
    conn.close()


# --- the bank ---

@pytest.mark.parametrize("slug", CODE)
def test_every_problem_has_answers_that_survive_the_text_form(slug):
    p, r = bank.problem(slug), random.Random(slug)
    small = p.edges() + [p.small(r) for _ in range(5)]
    for args in [*p.SAMPLES, *small]:
        want = bank.expected(p, args)
        assert bank._close(json.loads(json.dumps(want)), want)
        assert bank._same_text(p.RETURNS, bank.to_output(p.RETURNS, want) + "\n", bank.to_output(p.RETURNS, want))
    if hasattr(p, "slow"):
        assert all(bank._close(bank._plain(p.slow(*json.loads(json.dumps(a)))), bank.expected(p, a)) for a in small)
    assert 1 <= p.LEVEL <= 4 and p.TOPIC and p.IDEA


def test_every_sql_problem_answers_its_sample():
    for p in (bank.problem(s) for s in bank.slugs() if s not in CODE):
        assert bank.expected(p, p.SAMPLE)["rows"], p.TITLE


def test_quiz_questions_are_complete():
    for q in bank.quiz().values():
        assert len(set(q["options"])) == 4 and q["why"] and q["topic"] and q["area"] in ("cs", "ml")


def test_an_answer_is_checked_in_both_forms_and_a_slow_or_broken_one_fails():
    p = bank.problem("badge_check")
    cases = bank.samples(p)
    text = ot._solution(p, "function")
    assert all(r["ok"] for r in bank.check(p, text, cases, "function")[0])
    assert all(r["ok"] for r in bank.check(p, ot._solution(p, "stdin"), cases, "stdin")[0])
    assert not any(r["ok"] for r in bank.check(p, "print('maybe')", cases, "stdin")[0])
    [r] = bank.check(p, "def solution(code):\n    return 1 / 0", cases[:1], "function")[0]
    assert "ZeroDivisionError" in r["error"] and "/" not in r["error"].split("line")[0]
    sql = bank.problem("sql_managers")
    assert bank.check(sql, sql.QUERY, bank.samples(sql), "stdin")[0][0]["ok"]


def test_a_program_that_never_ends_is_stopped():
    rows, _ = sandbox.run_cases("while True: pass", ["1", "2"], how="stdin", limit=0.5, max_timeouts=1)
    assert [r["timed_out"] for r in rows] == [True, True]


# --- the test ---

@pytest.mark.parametrize("key", list(ot.FORMATS))
def test_a_format_asks_what_it_says_and_hides_the_answers(key):
    f, t = ot.FORMATS[key], ot.start(key)
    assert len(t["questions"]) == f["quiz"] + len(f["coding"])
    assert t["deadline"] - t["now"] == pytest.approx(60 * f["minutes"], abs=5)
    assert len({q["slug"] for q in ot._running()["data"]["questions"]}) == len(t["questions"])
    text = json.dumps(t)
    for q in ot._running()["data"]["questions"]:
        assert q["slug"] not in text
        hidden = bank.quiz()[q["slug"]]["why"] if q["kind"] == "quiz" else bank.problem(q["slug"]).IDEA
        assert json.dumps(hidden) not in text


def test_new_questions_come_before_known_ones_and_weak_topics_first():
    t = ot.start("four")
    asked = {q["slug"] for q in ot._running()["data"]["questions"]}
    ot.finish(t["id"])
    assert not asked & {q["slug"] for q in ot._choose(ot.FORMATS["four"], random.Random(1))}
    conn = connect()
    topics = {bank.problem(s).TOPIC for s in CODE}
    weak = bank.problem("badge_check").TOPIC
    conn.executemany("INSERT INTO attempts(confidence, correct, detail, score) VALUES(2, ?, ?, ?)",
                     [(int(x != weak), x, float(x != weak)) for x in topics])
    conn.execute("DELETE FROM online_tests")
    conn.commit()
    conn.close()
    f = {"coding": [("code", 1, 1)], "answer": "stdin"}
    assert {bank.problem(ot._choose(f, random.Random(n))[0]["slug"]).TOPIC for n in range(8)} == {weak}


def test_what_a_submission_tells_depends_on_the_format(graded):
    t = ot.start("print")
    told = ot.submit(t["id"], 0, "+-")
    assert told["passed"] == 1 and told["cases"][0]["ok"] and not told["cases"][1]["ok"]
    ot.finish(t["id"])
    t = ot.start("four")
    assert set(ot.submit(t["id"], 0, "+")) == {"at", "passed", "total"}
    ot.finish(t["id"])
    graded.clear()
    t = ot.start("blind")
    assert set(ot.submit(t["id"], 0, "+")) == {"at"} and not graded   # not even run before the end


def test_the_best_submission_counts_except_where_nothing_is_told(graded):
    for key, points in (("four", 1.0), ("blind", 0.0)):
        t = ot.start(key)
        ot.submit(t["id"], 0, "+")
        ot.submit(t["id"], 0, "-")
        q = ot.finish(t["id"])["questions"][0]
        assert q["points"] == points * q["of"]


def test_right_but_slow_gets_the_correctness_points_and_comes_back_soon(graded):
    t = ot.start("custom", {"minutes": 30, "code": 1, "sql": 0, "quiz": 0, "answer": "function", "feedback": "count"})
    row = ot._running()
    slug = next(s for s in CODE if hasattr(bank.problem(s), "slow"))
    row["data"]["questions"][0]["slug"] = slug
    ot._write(row)
    small = sum(c["group"] == "correct" for c in bank.hidden(slug))
    ot.submit(t["id"], 0, "+" * small + "-")
    r = ot.finish(t["id"])
    assert r["questions"][0]["points"] == 0.6 * r["questions"][0]["of"] and "too slow" in " ".join(r["advice"])
    attempt = connect().execute("SELECT correct, score, answer_type FROM attempts").fetchone()
    assert tuple(attempt) == (0, 0.4, "code")


def test_choices_wrong_ones_cost_points_and_none_is_not_recorded():
    t = ot.start("custom", {"minutes": 10, "code": 0, "sql": 0, "quiz": 3, "answer": "stdin", "feedback": "none", "negative": True})
    order = [q["order"] for q in ot._running()["data"]["questions"]]
    ot.save(t["id"], 0, choice=order[0].index(0))
    ot.save(t["id"], 1, choice=order[1].index(2))
    ot.save(t["id"], 2, choice=1)
    ot.save(t["id"], 2, clear=True)
    r = ot.finish(t["id"])
    assert [q["points"] for q in r["questions"]] == [10, -2.5, 0] and r["score"] == 25
    assert connect().execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 2


def test_when_time_is_up_the_editor_is_handed_in_and_changes_are_refused(graded):
    t = ot.start("single")
    ot.save(t["id"], 0, answer="+")
    past_deadline(t["id"])
    with pytest.raises(ot.TestError) as e:
        ot.save(t["id"], 0, answer="-")
    assert e.value.extra == {"over": True}
    assert ot.current() is None
    assert ot.results()[0]["score"] == 100
    assert ot.finish(t["id"])["score"] == 100   # a second finish changes nothing
    assert connect().execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 1


def test_only_one_test_runs_and_custom_values_are_checked():
    ot.start("single")
    with pytest.raises(ot.TestError):
        ot.start("print")
    ok = {"minutes": 60, "code": 1, "sql": 0, "quiz": 0, "answer": "stdin", "feedback": "none"}
    for wrong in ({"minutes": 5}, {"code": 99}, {"code": 0}, {"answer": "voice"}, {"code": True}):
        with pytest.raises(ot.TestError):
            ot._custom({**ok, **wrong})
    big = ot._custom({**ok, "code": 6, "sql": 4, "quiz": 30})
    assert len(ot._choose(big, random.Random(0))) == 40


def test_the_report_and_the_note_to_the_tutor(graded, home):
    t = ot.start("single")
    assert "Do not help" in ot.block()
    ot.note(t["id"], "away")
    ot.submit(t["id"], 0, "-")
    ot.finish(t["id"], {"0": 3})
    text = (home / "workspace" / "online-tests" / f"test-{t['id']}.md").read_text()
    assert "confidence 3 of 3" in text and "A case that failed" in text and "Left the page 1 times" in text
    assert "(/workspace" not in ot.block(for_agent=True) and str(home.name) in ot.block(for_agent=True)
    assert "Do not help" not in ot.block() and f"test-{t['id']}.md" in ot.block()


# --- web and terminal ---

def test_the_page_and_its_routes(graded):
    c = TestClient(webapp.create_app())
    assert "Online test" in c.get("/test").text and "location.href='/test'" in c.get("/").text
    assert c.get("/api/test").json()["running"] is None
    t = c.post("/api/test/start", json={"format": "print"}).json()
    q = {"id": t["id"], "n": 0}
    assert c.post("/api/test/save", json={**q, "answer": "x"}).json() == {"ok": True}
    assert c.get("/api/test").json()["running"]["questions"][0]["draft"] == "x"
    assert c.post("/api/test/submit", json={**q, "answer": "+"}).json()["passed"] > 0
    assert c.post("/api/test/submit", json={**q, "n": 9, "answer": "+"}).status_code == 404
    assert c.post("/api/test/note", json={"id": t["id"], "what": "pastes"}).status_code == 200
    r = c.post("/api/test/finish", json={"id": t["id"], "sure": {"0": 1}}).json()
    assert r["pastes"] == 1 and c.get(f"/api/test/result/{t['id']}").json()["score"] == r["score"]
    assert c.get("/api/test/result/99").status_code == 404


def test_the_terminal_command(graded, home):
    def run(*args, **kw):
        return CliRunner().invoke(cli.app, ["online-test", *args], **kw)
    assert "HackerRank" in run().output
    assert run("show", "1").exit_code == 1
    assert "Three" not in run("start", "campus").output
    assert "a)" in run("show", "1").output and "Saved" in run("submit", "1", "--choice", "b").output
    run("show", "11")
    file = home / "workspace" / "online-tests" / "test-1" / "question-11.py"
    assert file.exists()
    file.write_text("+")
    assert "hidden cases pass" in run("submit", "11").output
    assert "of 100" in run("finish", input="3\n").output and "of 100" in run("result").output
