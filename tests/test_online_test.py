"""Online tests: the question bank, choosing, the clock, what each format tells, scoring and the report."""

import json
import random

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from eklavya import cli, online_test as ot, sandbox, test_bank as bank, test_langs as langs, test_writer as writer, webapp
from eklavya.db import connect, init_db

CODE = [s for s in bank.slugs() if not bank.is_sql(bank.problem(s))]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    monkeypatch.setattr(writer, "ready", lambda: False)   # no model is asked in these tests
    init_db()
    return tmp_path


@pytest.fixture
def graded(monkeypatch):
    """No sandbox: an answer is the list of hidden cases it passes, written as `+++-`, repeated to the end."""
    seen = []

    def check(p, answer, cases, how, lang="python"):
        seen.append(answer)
        marks = answer.strip() or "-"
        return [{"ok": marks[min(i, len(marks) - 1)] == "+", "got": [] if not bank.is_sql(p) else {"columns": [], "rows": []},
                 "error": "", "stdout": "", "timed_out": False, "seconds": 0.1, "build": False} for i, _ in enumerate(cases)], ""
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
    text = bank.solution(p, "function")[0]
    assert all(r["ok"] for r in bank.check(p, text, cases, "function")[0])
    assert all(r["ok"] for r in bank.check(p, bank.solution(p, "stdin")[0], cases, "stdin")[0])
    assert not any(r["ok"] for r in bank.check(p, "print('maybe')", cases, "stdin")[0])
    [r] = bank.check(p, "def solution(code):\n    return 1 / 0", cases[:1], "function")[0]
    assert "ZeroDivisionError" in r["error"] and "/" not in r["error"].split("line")[0]
    sql = bank.problem("sql_managers")
    assert bank.check(sql, sql.QUERY, bank.samples(sql), "stdin")[0][0]["ok"]


def test_a_program_that_never_ends_is_stopped():
    rows, _ = sandbox.run_cases("while True: pass", ["1", "2"], how="stdin", limit=0.5, max_timeouts=1)
    assert [r["timed_out"] for r in rows] == [True, True]


# --- other languages ---

OTHER = ["java", "cpp", "javascript"]
EXAMPLES = ["digit_steps", "seat_groups", "version_order", "turn_the_ring", "ml_nearest", "badge_check"]   # between them every type


def needs(lang):
    if not langs.tools(lang):
        pytest.skip(f"no {lang} here")


@pytest.mark.parametrize("slug", CODE)
def test_every_problem_can_be_answered_in_every_language(slug):
    p = bank.problem(slug)
    for lang in OTHER:
        assert bank._file(p, "answers", lang), (slug, lang)
        assert hasattr(p, "BROKEN") == bool(bank._file(p, "broken", lang)), (slug, lang)
    wide = {n for i, (n, _) in enumerate(p.PARAMS) for c in bank.samples(p) + bank.hidden(slug) if writer._biggest(c["args"][i]) >= 2**31}
    wide |= {"return" for c in bank.hidden(slug) if writer._biggest(c["expected"]) >= 2**31}
    assert wide <= set(getattr(p, "WIDE", ()))
    assert all(writer._biggest([c["args"], c["expected"]]) < 2**53 for c in bank.hidden(slug))   # exact in JavaScript


@pytest.mark.parametrize("lang", OTHER)
@pytest.mark.parametrize("slug", EXAMPLES)
def test_answers_in_other_languages_run_in_both_forms(lang, slug):
    needs(lang)
    p = bank.problem(slug)
    for how in ("function", "stdin"):
        text, said = bank.solution(p, how, lang)
        rows, problem = bank.check(p, text, bank.samples(p) + bank.hidden(slug)[:4], how, lang)
        assert said == lang and rows and all(r["ok"] for r in rows), (problem, rows[:1])


@pytest.mark.parametrize("lang", OTHER)
def test_a_repair_starts_with_code_that_runs_and_is_wrong(lang):
    needs(lang)
    for slug in (s for s in CODE if hasattr(bank.problem(s), "BROKEN")):
        p = bank.problem(slug)
        cases = [c for c in bank.hidden(slug) if c["group"] == "correct"]
        rows, _ = bank.check(p, bank.starter(p, "function", lang), cases, "function", lang)
        assert not rows[0]["build"] and not all(r["ok"] for r in rows), slug


@pytest.mark.parametrize("lang, code, told", [
    ("java", "class Solution { public boolean solution(String code) { return 1; } }", "Solution.java:1"),
    ("cpp", "bool solution(int x) { return y; }", "solution.cpp:1"),
])
def test_what_does_not_compile_says_so_without_our_folders(lang, code, told):
    needs(lang)
    p = bank.problem("badge_check")
    rows, _ = bank.check(p, code, bank.samples(p), "function", lang)
    assert all(r["build"] and not r["ok"] for r in rows)
    assert told in rows[0]["error"] and "/eklavya" not in rows[0]["error"] and "ek_main" not in rows[0]["error"]


@pytest.mark.parametrize("lang, code, told", [
    ("java", "class Solution { public boolean solution(String code) { return code.charAt(999) == 'a'; } }", "Solution.java:1"),
    ("cpp", '#include <bits/stdc++.h>\nusing namespace std;\nbool solution(string& code) { throw runtime_error("no such thing"); }', "no such thing"),
    ("javascript", "function solution(code) {\n    return code.nothing.here;\n}", "solution.js:2"),
])
def test_a_crash_is_shown_with_its_line(lang, code, told):
    needs(lang)
    p = bank.problem("badge_check")
    [r] = bank.check(p, code, bank.samples(p)[:1], "function", lang)[0]
    assert not r["ok"] and not r["build"] and told in r["error"] and "EkMain" not in r["error"] and "node:internal" not in r["error"]


@pytest.mark.parametrize("lang, code", [
    ("java", "public class Main { public static void main(String[] a) { while (true) { } } }"), ("cpp", "int main() { volatile int x = 0; while (true) x = x; }"), ("javascript", "while (true) { }")])
def test_a_program_without_an_end_is_stopped_in_every_language(lang, code):
    needs(lang)
    [r] = bank.check(bank.problem("badge_check"), code, bank.samples(bank.problem("badge_check"))[:1], "stdin", lang)[0]
    assert r["timed_out"] and not r["ok"]


@pytest.mark.parametrize("always, exits", [(False, 0), (True, -11)])
def test_a_runtime_that_dies_without_a_word_gets_one_more_try(always, exits):
    code = f"import os\nfirst = not os.path.exists('seen')\nopen('seen', 'a').write('x')\nif first or {always}: os.kill(os.getpid(), 11)\nprint(open('seen').read())"
    [r], _ = sandbox.run_cases(code, ["1"], how="stdin", limit=5)
    assert r["exit"] == exits and (always or r["stdout"] == "xx\n")


@pytest.mark.skipif(not sandbox.jail_active(), reason="no jail here")
@pytest.mark.parametrize("lang, code", [
    ("java", "import java.nio.file.*;\npublic class Main { public static void main(String[] a) throws Exception { System.out.print(Files.readString(Path.of(\"PATH\"))); } }"),
    ("cpp", '#include <bits/stdc++.h>\nint main() { std::ifstream f("PATH"); std::string s; std::getline(f, s); std::cout << s; }'),
    ("javascript", 'console.log(require("fs").readFileSync("PATH", "utf8"))'),
])
def test_other_languages_cannot_read_your_files_either(lang, code, tmp_path):
    needs(lang)
    (tmp_path / "private.txt").write_text("secret")
    p = bank.problem("badge_check")
    [r] = bank.check(p, code.replace("PATH", str(tmp_path / "private.txt")), bank.samples(p)[:1], "stdin", lang)[0]
    assert "secret" not in r["got"] + r["error"]


def test_a_question_keeps_a_draft_per_language(monkeypatch):
    monkeypatch.setattr(langs, "available", lambda: list(langs.NAMES))
    t = ot.start("print")
    fix_or_code = t["questions"][0]
    assert fix_or_code["language"] == "python" and len(fix_or_code["languages"]) == 4
    t = ot.language(t["id"], 0, "java", answer="my python")
    assert t["questions"][0]["language"] == "java" and "class Main" in t["questions"][0]["draft"]
    assert [q["language"] for q in t["questions"]] == ["java", "sql", "java"]   # the one not begun yet follows
    ot.save(t["id"], 2, answer="// begun")
    t = ot.language(t["id"], 0, "cpp", answer="my java")
    assert t["questions"][2]["language"] == "java" and t["questions"][2]["draft"] == "// begun"
    assert ot.language(t["id"], 0, "python")["questions"][0]["draft"] == "my python"
    assert ot.language(t["id"], 0, "java")["questions"][0]["draft"] == "my java"
    with pytest.raises(ot.TestError):
        ot.language(t["id"], 1, "java")   # SQL stays SQL
    conn = connect()
    conn.execute("UPDATE online_tests SET ended_at = 1, score = 1")
    conn.commit()
    assert ot.start("single")["questions"][0]["language"] in ("java", "sql")   # what they wrote last


def test_a_test_from_before_the_languages_still_opens(graded):
    t = ot.start("four")
    row = ot._running()
    row["data"].pop("lang")
    for q in row["data"]["questions"]:
        q.pop("lang")
    ot._write(row)
    assert {q["language"] for q in ot.current()["questions"]} == {"python"}
    ot.submit(t["id"], 0, "+")
    assert ot.finish(t["id"])["questions"][0]["language"] == "Python"


# --- questions written for the learner ---

DRAFT = """<title>Even steps</title><params>[["steps", "int[]"]]</params><returns>int</returns>
<statement>Return the sum of the even numbers in `steps`, or 0 if there are none.</statement><limits>["1 to 100 000 numbers from -1000 to 1000"]</limits>
<samples>[[[1, 2, 4]]]</samples><why>2 + 4.</why><idea>One loop.</idea>
<solution>def solution(steps):
    return sum(x for x in steps if x % 2 == 0)</solution>
<slow>def solution(steps):
    if len(steps) > 1000:
        while True: pass
    return sum(x for x in steps if x % 2 == 0)</slow>
<wrong1>def solution(steps):
    return sum(x for x in steps if x % 2)</wrong1>
<wrong2>def solution(steps):
    return sum(x for x in steps if x > 0 and x % 2 == 0)</wrong2>
<cases>def edges():
    return [[[1]], [[2]], [[0]], [[-2, 3]], [[-4, -6]], [[7, 8, 9]]]
def small(r):
    return [[r.randint(-9, 9) for _ in range(6)]]
def big(r):
    return [[[r.randint(-1000, 1000) for _ in range(100_000)]]]</cases>"""
RIGHT = "<solution>def solution(steps):\n    return sum(x for x in steps if x % 2 == 0)</solution><idea>**Zero** is even too.</idea>"


@pytest.fixture
def quick_limit(monkeypatch):
    monkeypatch.setitem(langs.LIMITS, "python", 2.0)
    monkeypatch.setattr(writer, "QUICK", 0.9)   # a busy computer is not a slow solution


def model(*answers):
    from types import SimpleNamespace

    left, asked = list(answers), []

    def invoke(messages):
        asked.append(str(messages[-1].content))
        return SimpleNamespace(content=left.pop(0))
    return SimpleNamespace(invoke=invoke, asked=asked)


def test_a_written_problem_is_proved_stored_and_asked_first(quick_limit):
    solver = model(RIGHT)
    slug = writer.write("code", 2, "A topic", author=model(DRAFT), solver=solver)
    assert "wrong1" not in solver.asked[0] and "One loop" not in solver.asked[0] and "<cases>" not in solver.asked[0]   # it sees what the learner sees
    p = bank.problem(slug)
    assert p.IDEA == "Zero is even too."   # from the one who solved it, without Markdown
    assert writer.slugs() == [slug] and p.TITLE == "Even steps" and {c["group"] for c in p.CASES} == {"sample", "correct", "fast"}
    ot.start("custom", {"minutes": 30, "code": 1, "sql": 0, "quiz": 0, "answer": "function", "feedback": "count"})   # one question of level 2
    row = ot._running()
    assert row["data"]["questions"][0]["slug"] == slug
    assert ot.submit(row["id"], 0, p.ANSWERS["python"])["passed"] == len(bank.hidden(slug))
    q = ot.finish(row["id"])["questions"][0]
    assert q["own"] == slug and q["points"] == q["of"]
    writer.drop(slug)
    assert writer.slugs() == [] and ot.result(row["id"])["questions"][0]["title"] == "Even steps"   # old results still open


@pytest.mark.parametrize("change, why", [
    (("x % 2 == 0)</solution>", "x % 2 == 0 or x == 7)</solution>"), "disagree"),
    (("while True: pass", "pass"), "finishes the large cases"),
    (("return sum(x for x in steps if x % 2)</wrong1>", "return sum(x for x in steps if x % 2 == 0)</wrong1>"), None),
    (("[[1]], [[2]]", '[["a"]], [[2]]'), "types of <params>"),
    (("return [[[1]], [[2]]", "return [[1], [[2]]"), None),   # one parameter without the list around it
    (("<why>2 + 4.</why>", ""), "section <why> is missing"),
    (("return [[[1]]", "return\n    [[[1]]"), "must return lists"),
])
def test_a_draft_with_a_flaw_is_refused_and_its_author_told_why(change, why, quick_limit):
    author = model(DRAFT.replace(*change), DRAFT)
    writer.write("code", 3, "A topic", author=author, solver=model(RIGHT))
    assert len(writer.slugs()) == 1 and (why in author.asked[1] if why else len(author.asked) == 1)   # one real mistake is enough


def test_random_cases_are_searched_for_one_that_catches_a_rare_mistake(quick_limit):
    rare = DRAFT.replace("x > 0 and x % 2 == 0", "x % 2 == 0 and x != -8").replace("sum(x for x in steps if x % 2)</wrong1>", "sum(x for x in steps if x % 2 == 0)</wrong1>")
    p = bank.problem(writer.write("code", 2, "A topic", author=model(rare), solver=model(RIGHT)))
    assert any(-8 in c["args"][0] for c in p.CASES if c["group"] == "correct")
    nothing = rare.replace(" and x != -8", "")
    author = model(nothing, DRAFT)
    writer.write("code", 2, "A topic", author=author, solver=model(RIGHT))
    assert "Neither <wrong1> nor <wrong2>" in author.asked[1]


def test_a_problem_two_models_read_differently_is_never_stored(quick_limit, monkeypatch):
    other = RIGHT.replace("== 0", "== 0 and x")   # agrees
    assert writer.write("code", 2, "A topic", author=model(DRAFT), solver=model(other))
    disagrees = RIGHT.replace("sum(", "len(list(").replace("== 0)", "== 0))")
    monkeypatch.setattr(writer, "ATTEMPTS", 2)
    with pytest.raises(writer.Refused) as e:
        writer.write("code", 2, "A topic", author=model(*[DRAFT] * 2), solver=model(*[disagrees] * 2))
    assert "saw only the statement" in str(e.value) and len(writer.slugs()) == 1


def test_a_written_repair_starts_from_the_mistake_that_is_harder_to_see():
    slug = writer.write("fix", 1, "A topic", author=model(DRAFT), solver=model(RIGHT))
    p = bank.problem(slug)
    assert bank.kind(p) == "fix" and "x > 0" in bank.starter(p, "function") and bank.languages(p) == ["python"]


def test_a_written_sql_question():
    draft = """<title>Late orders</title><statement>Return ids of late orders.
Columns: `id`. Order by id.</statement><schema>CREATE TABLE orders(id INTEGER, days INTEGER);</schema><sample>{"orders": [[1, 9], [2, 3], [3, 8]]}</sample><why>9 and 8.</why><idea>A filter.</idea>
<solution>SELECT id FROM orders WHERE days > 7 ORDER BY id</solution><wrong1>SELECT id FROM orders WHERE days >= 7 ORDER BY id</wrong1><wrong2>SELECT id FROM orders WHERE NOT days <= 7 OR days IS NULL ORDER BY id</wrong2>
<cases>def edges():
    return [{"orders": []}, {"orders": [[1, 7]]}, {"orders": [[1, None], [2, 8]]}, {"orders": [{"id": 5, "days": 10}, [4, 11]]}, {"orders": [[1, 100]]}]
def small(r):
    return {"orders": [[i, r.randint(5, 9)] for i in range(4)]}</cases>"""
    slug = writer.write("sql", 2, "SQL", author=model(draft), solver=model("<solution>SELECT id FROM orders WHERE days > 7 ORDER BY 1</solution>"))
    p = bank.problem(slug)
    assert bank.is_sql(p) and bank.solution(p, "function")[1] == "sql" and len(bank.hidden(slug)) == 13


def test_written_choices_are_kept_only_where_both_models_agree(monkeypatch):
    topic = next(q["topic"] for q in bank.quiz().values() if q["area"] == "cs")
    made = [{"topic": topic, "q": f"New {n}?", "code": "", "options": ["yes", "no", "maybe", "never"], "why": "Because."} for n in range(2)]
    long = {**made[0], "q": "Given away?", "options": ["the only answer that is long and careful", "no", "maybe", "never"]}
    r = random.Random(3)
    seeded = random.Random(3)
    monkeypatch.setattr(writer.random, "Random", lambda: seeded)
    right = ["abcd"[r.sample(range(4), 4).index(0)] for _ in made]
    solver = model(json.dumps({"answers": {"0": right[0], "1": "none"}}))
    [slug] = writer.write_quiz("cs", author=model(json.dumps({"questions": [long, *made]})), solver=solver)
    assert bank.quiz()[slug]["q"] == "New 0?" and "Because" not in solver.asked[0]
    writer.drop(slug)
    assert bank.quiz()[slug]["dropped"]


def test_more_are_written_only_when_the_bank_runs_low(monkeypatch):
    calls = []
    monkeypatch.setattr(writer, "ready", lambda: True)
    monkeypatch.setattr(writer, "start", lambda *a: calls.append(a))
    writer.refill(ot.FORMATS["four"])
    assert not calls
    seen = {s: 1 for s in CODE if bank.problem(s).LEVEL == 4}
    monkeypatch.setattr(ot, "_history", lambda: (seen, {}))
    writer.refill(ot.FORMATS["four"])
    assert calls == [("code", 4)]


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
    assert not asked & {q["slug"] for q in ot._choose(ot.FORMATS["four"], random.Random(1), "python")}
    conn = connect()
    topics = {bank.problem(s).TOPIC for s in CODE}
    weak = bank.problem("badge_check").TOPIC
    conn.executemany("INSERT INTO attempts(confidence, correct, detail, score) VALUES(2, ?, ?, ?)",
                     [(int(x != weak), x, float(x != weak)) for x in topics])
    conn.execute("DELETE FROM online_tests")
    conn.commit()
    conn.close()
    f = {"coding": [("code", 1, 1)], "answer": "stdin"}
    assert {bank.problem(ot._choose(f, random.Random(n), "python")[0]["slug"]).TOPIC for n in range(8)} == {weak}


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
    assert len(ot._choose(big, random.Random(0), "python")) == 40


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
    home = c.get("/api/test").json()
    assert home["languages"][0] == {"key": "python", "name": "Python"} and home["write"]["state"] == "idle"
    assert c.post("/api/test/write", json={"kind": "code"}).status_code == 400   # no model key here
    assert c.post("/api/test/start", json={"format": "single", "language": "cobol"}).status_code == 400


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
