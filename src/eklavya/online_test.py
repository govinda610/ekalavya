"""Online tests: a timed set of questions as companies send them before an interview.

Test platforms differ in a handful of ways, and FORMATS holds those as settings over one bank of
problems (test_bank.py): whether an answer reads input and prints or fills in a function, what a
submission tells you, whether multiple-choice or SQL questions are part of it, and the clock.
Each coding question can be answered in any language this computer runs (test_langs.py).
`custom` takes the same settings from the learner's own invitation.

A test is one row in `online_tests`; its questions, drafts and submissions are JSON in `data`. The
clock is kept here: after the deadline nothing can be saved, and what was in the editor is handed in.
Hidden cases decide the score. Finishing records an ordinary graded attempt per answered question and
writes a report into the workspace, which the tutor reads to go through it with the learner.
"""

from __future__ import annotations

import json
import random
import threading
import time

from . import test_bank as bank
from . import test_langs as langs
from .db import connect
from .exercises import ExerciseError as TestError
from .exercises import _run_slot
from .workspace import real_paths, workspace_dir

GRACE_SECONDS = 20      # for the last save to arrive
MAX_ANSWER = 60_000     # characters of code
MAX_TRIES = 40          # submissions per question
POINTS = {1: 100, 2: 150, 3: 200, 4: 300}   # by level: harder ones are worth more
QUIZ_POINTS, FAST_SHARE = 10, 0.4
PASTE_SIZE = 200        # characters: what a platform would notice

_TABLE = """CREATE TABLE IF NOT EXISTS online_tests (
    id INTEGER PRIMARY KEY, format TEXT NOT NULL, started_at REAL NOT NULL, deadline REAL NOT NULL,
    ended_at REAL, score REAL, data TEXT NOT NULL)"""
_lock = threading.Lock()

# coding: (kinds, levels) per question. answer: "stdin" or "function".
# feedback after a submission: "cases" (each hidden case passed or not), "count" (how many), "none".
FORMATS: dict[str, dict] = {
    "print": {"name": "Read input, print output", "like": "HackerRank, HackerEarth", "minutes": 90, "answer": "stdin",
              "feedback": "cases", "coding": [("code fix", 2, 2), ("sql", 2, 3), ("code", 3, 3)], "quiz": 0,
              "about": "You write whole programs: read the input as text, print exactly what is asked. One question is SQL."},
    "four": {"name": "Four tasks, rising difficulty", "like": "CodeSignal's general assessment", "minutes": 70, "answer": "function",
             "feedback": "count", "coding": [("code", 1, 1), ("code fix", 1, 2), ("code", 3, 3), ("code", 4, 4)], "quiz": 0,
             "about": "The first two should take minutes, the third is long, the fourth needs the right idea to be quick enough."},
    "blind": {"name": "No result until the end", "like": "Codility", "minutes": 90, "answer": "function",
              "feedback": "none", "coding": [("fix", 1, 2), ("code", 3, 3), ("code", 4, 4)], "quiz": 0,
              "about": "You see only the example. Correctness and speed are scored separately, and you learn neither before the end."},
    "campus": {"name": "Multiple choice, then code", "like": "Mercer Mettl, HackerEarth and campus tests", "minutes": 60, "answer": "stdin",
               "feedback": "cases", "coding": [("code", 1, 1), ("code", 2, 2)], "quiz": 10, "area": "cs", "negative": True,
               "about": "Ten quick questions where a wrong answer costs points, then two programs. The clock is the hard part."},
    "ml": {"name": "Machine learning, no libraries", "like": "CodeSignal's machine learning assessment", "minutes": 70, "answer": "function",
           "feedback": "count", "coding": [("code", 1, 2), ("ml", 1, 2), ("ml", 3, 4)], "quiz": 6, "area": "ml",
           "about": "Six questions on fundamentals, one on data handling, and two parts of well-known models written by hand."},
    "single": {"name": "One question", "like": "a daily warm-up", "minutes": 25, "answer": "stdin",
               "feedback": "cases", "coding": [("code fix sql", 2, 3)], "quiz": 0,
               "about": "One problem in full test conditions, for a day with half an hour."},
}


def rules(f: dict) -> list[str]:
    """What the learner is told before the clock starts."""
    n, quiz = len(f["coding"]), f.get("quiz", 0)
    coding = f"{n} coding question{'s' if n != 1 else ''}"
    out = [f"{f['minutes']} minutes for " + (f"{quiz} multiple-choice questions and {coding}" if quiz else coding)
           + ". The clock does not stop, and you can go back and forth between questions."]
    if n:
        out.append("Your program reads its input as text and prints the answer. Print nothing else." if f["answer"] == "stdin"
                   else "You fill in a function called `solution` and return the answer.")
        out.append("Run uses the sample cases" + (" or your own input" if f["answer"] == "stdin" else "") + ". Hidden cases decide the score, and some are large: slow code loses those points.")
        out.append("You choose the language for each question: " + ", ".join(langs.NAMES[k] for k in langs.available()) + ". Repair and SQL questions may allow fewer.")
        out.append({"cases": "A submission shows which hidden cases passed, not what is in them. Your best submission counts.",
                    "count": "A submission shows how many hidden cases passed, not which. Your best submission counts.",
                    "none": "A submission only says that it arrived. Your last one counts, and you see the result when the test is over."}[f["feedback"]])
    if f.get("negative"):
        out.append(f"A right choice gives {QUIZ_POINTS} points, a wrong one takes away {QUIZ_POINTS / 4:g}. No answer costs nothing.")
    out.append("When time is up, whatever is in the editor is handed in. Leaving the page and large pastes are counted, as real tests do.")
    return out


def formats() -> list[dict]:
    return [{"key": k, "name": f["name"], "like": f["like"], "minutes": f["minutes"], "about": f["about"], "rules": rules(f)}
            for k, f in FORMATS.items()]


def _custom(c: dict) -> dict:
    """A format from the learner's invitation. Harder questions come later, as they do in most tests."""
    def number(key, low, high, what):
        v = c.get(key, 0)
        if not isinstance(v, int) or isinstance(v, bool) or not low <= v <= high:
            raise TestError(f"{what} must be from {low} to {high}.")
        return v
    minutes = number("minutes", 10, 240, "The minutes")
    code, sql, quiz = number("code", 0, 6, "The coding questions"), number("sql", 0, 4, "The SQL questions"), number("quiz", 0, 30, "The multiple-choice questions")
    if not code + sql + quiz:
        raise TestError("Choose at least one question.")
    if c.get("answer") not in ("stdin", "function") or c.get("feedback") not in ("cases", "count", "none"):
        raise TestError("Choose how you answer and what a submission shows.")
    steps = {1: [2], 2: [1, 3], 3: [1, 2, 3], 4: [1, 2, 3, 4]}.get(code) or [1, 2, 2, 3, 3, 4][:code]
    return {"name": "From your invitation", "like": "", "minutes": minutes, "answer": c["answer"], "feedback": c["feedback"],
            "coding": [("code fix" if n < 3 else "code", n, n) for n in steps[:code]] + [("sql", 1, 4)] * sql, "quiz": quiz,
            "area": "ml" if c.get("area") == "ml" else "cs", "negative": bool(c.get("negative")), "about": ""}


# --- storage ----------------------------------------------------------------------------------------

def _conn():
    conn = connect()
    conn.execute(_TABLE)
    return conn


def _row(where: str, *args) -> dict | None:
    conn = _conn()
    try:
        r = conn.execute(f"SELECT * FROM online_tests WHERE {where}", args).fetchone()
    finally:
        conn.close()
    return {**dict(r), "data": json.loads(r["data"])} if r else None


def _write(t: dict) -> None:
    conn = _conn()
    try:
        conn.execute("UPDATE online_tests SET ended_at = ?, score = ?, data = ? WHERE id = ?",
                     (t["ended_at"], t["score"], json.dumps(t["data"]), t["id"]))
        conn.commit()
    finally:
        conn.close()


def _running() -> dict | None:
    return _row("ended_at IS NULL ORDER BY id DESC LIMIT 1")


def _open(test_id) -> dict:
    """The running test, for a change to it. Refused once its time is up."""
    t = _row("id = ?", test_id)
    if not t:
        raise TestError("There is no such test.", 404)
    if t["ended_at"] or time.time() > t["deadline"] + GRACE_SECONDS:
        raise TestError("This test is over.", 409, over=True)
    return t


def _question(t: dict, i) -> dict:
    if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(t["data"]["questions"]):
        raise TestError("There is no such question.", 404)
    return t["data"]["questions"][i]


# --- choosing questions -----------------------------------------------------------------------------

def _history() -> tuple[dict, dict]:
    """How often each question was asked before, and how well each topic goes (0 to 1)."""
    conn = _conn()
    try:
        asked: dict[str, int] = {}
        for r in conn.execute("SELECT data FROM online_tests"):
            for q in json.loads(r["data"])["questions"]:
                asked[q["slug"]] = asked.get(q["slug"], 0) + 1
        good = {r["detail"]: r["s"] for r in conn.execute(
            "SELECT detail, AVG(COALESCE(score, correct)) AS s FROM attempts GROUP BY detail")}
    finally:
        conn.close()
    return asked, good


def _choose(f: dict, r: random.Random, lang: str) -> list[dict]:
    """New questions first (those written for the learner before ours), then the weaker topics, and no topic twice if it can be helped."""
    from . import test_writer

    asked, good = _history()
    chosen, topics = [], set()

    def best(options: list[tuple[str, str]]) -> str:
        slug, topic = min(options, key=lambda o: (asked.get(o[0], 0), not o[0].startswith("own-"), o[1] in topics, good.get(o[1], 0.5) + r.random() * 0.4))
        topics.add(topic)
        chosen.append(slug)
        return slug

    questions = []
    for _ in range(f.get("quiz", 0)):
        slug = best([(k, q["topic"]) for k, q in bank.quiz().items() if q["area"] == f["area"] and k not in chosen and not q.get("dropped")])
        questions.append({"kind": "quiz", "slug": slug, "order": r.sample(range(4), 4), "choice": None, "seconds": 0})
    topics.clear()
    for kinds, low, high in f["coding"]:
        fits = [(s, bank.problem(s)) for s in (*bank.slugs(), *test_writer.slugs()) if s not in chosen]
        fits = [(s, p) for s, p in fits if bank.kind(p) in kinds.split() and low <= p.LEVEL <= high]
        mine = [(s, p) for s, p in fits if lang in bank.languages(p) or bank.is_sql(p)]   # a repair may not exist in it
        p = bank.problem(slug := best([(s, p.TOPIC) for s, p in mine or fits]))
        use = lang if lang in bank.languages(p) else bank.languages(p)[0]
        questions.append({"kind": bank.kind(p), "slug": slug, "lang": use, "draft": bank.starter(p, f["answer"], use), "tries": [], "seconds": 0})
    return questions


def last_language() -> str:
    """What the learner wrote in last time."""
    t = _row("1 ORDER BY id DESC LIMIT 1")
    lang = t["data"].get("lang", "python") if t else "python"
    return lang if lang in langs.available() else "python"


def start(key: str, custom: dict | None = None, lang: str | None = None) -> dict:
    if key == "surprise":
        key = random.choice([k for k in FORMATS if k != "single"])
    if key != "custom" and key not in FORMATS:
        raise TestError("There is no such kind of test.", 404)
    f = _custom(custom or {}) if key == "custom" else FORMATS[key]
    lang = lang or last_language()
    if lang not in langs.available():
        raise TestError(f"{langs.NAMES[lang]} is not installed here. It needs {langs.INSTALL[lang]}." if lang in langs.NAMES
                        else "Choose one of these languages: " + ", ".join(langs.available()) + ".")
    settle()
    with _lock:
        if _running():
            raise TestError("A test is already running. Finish it first.", 409)
        questions, now = _choose(f, random.Random(), lang), time.time()
        data = {**{k: f.get(k) for k in ("name", "like", "minutes", "answer", "feedback", "negative")},
                "lang": lang, "questions": questions, "at": [0, now], "away": 0, "pastes": 0}
        conn = _conn()
        try:
            conn.execute("INSERT INTO online_tests(format, started_at, deadline, data) VALUES(?, ?, ?, ?)",
                         (key, now, now + 60 * f["minutes"], json.dumps(data)))
            conn.commit()
        finally:
            conn.close()
    return current()


# --- during the test --------------------------------------------------------------------------------

def _shown(i: int, q: dict, d: dict) -> dict:
    """One question as the learner sees it while the clock runs."""
    if q["kind"] == "quiz":
        item = bank.quiz()[q["slug"]]
        return {"n": i, "kind": "quiz", "points": QUIZ_POINTS, "q": item["q"], "code": item["code"],
                "options": [item["options"][k] for k in q["order"]], "choice": q["choice"]}
    p, lang = bank.problem(q["slug"]), _lang(q)
    out = {"n": i, "kind": q["kind"], "points": POINTS[p.LEVEL], "title": p.TITLE, "statement": p.STATEMENT, "why": p.WHY,
           "draft": q["draft"], "starter": bank.starter(p, d["answer"], lang), "language": lang,
           "languages": [{"key": k, "name": langs.NAMES[k]} for k in bank.languages(p)] if not bank.is_sql(p) else [],
           "tries": [_told(x, d["feedback"]) for x in q["tries"]]}
    if bank.is_sql(p):
        return {**out, "schema": p.SCHEMA, "tables": p.SAMPLE, "limits": [], "samples": [{"output": bank.samples(p)[0]["expected"]}]}
    stdin = d["answer"] == "stdin"
    samples = []
    for c in bank.samples(p):
        samples.append({"input": bank.to_input(p.PARAMS, c["args"]), "output": bank.to_output(p.RETURNS, c["expected"])} if stdin else
                       {"input": _arguments(p, c["args"], lang), "output": langs.literal(c["expected"], lang)})
    return {**out, "limits": [*p.LIMITS, f"time limit: {langs.LIMITS[lang]:g} seconds for each case in {langs.NAMES[lang]}"], "samples": samples,
            "input_format": bank.input_format(p) if stdin else [], "output_format": bank.output_format(p) if stdin else
            (f"Return `{langs.type_name(langs.returns(p), lang)}`." + (" Answers within 0.0001 of the right one are accepted." if p.RETURNS.startswith("float") else ""))}


def _lang(q: dict) -> str:
    """The language a question is answered in; the first tests knew only Python and SQL."""
    return q.get("lang") or ("sql" if q["kind"] == "sql" else "python")


def _arguments(p, args: list, lang: str) -> str:
    return "\n".join(f"{n} = {langs.literal(v, lang)}" for (n, _), v in zip(p.PARAMS, args))


def _told(x: dict, feedback: str) -> dict:
    """What a submission tells the learner before the end."""
    if feedback == "none":
        return {"at": x["at"]}
    out = {"at": x["at"], "passed": sum(x["ok"]), "total": len(x["ok"])}
    if x.get("build"):
        out["build"] = x["build"]
    if feedback == "cases":
        out["cases"] = [{"ok": ok, "slow": slow} for ok, slow in zip(x["ok"], x["slow"])]
    return out


def current() -> dict | None:
    """The running test for the page, or None. One whose time is up is handed in first."""
    settle()
    t = _running()
    if not t:
        return None
    d = t["data"]
    return {"id": t["id"], "name": d["name"], "like": d["like"], "minutes": d["minutes"], "deadline": t["deadline"], "now": time.time(),
            "answer": d["answer"], "feedback": d["feedback"], "negative": d["negative"], "at": d["at"][0],
            "questions": [_shown(i, q, d) for i, q in enumerate(d["questions"])]}


def _clock(t: dict, i: int) -> None:
    """Time goes to the question on the screen; `i` is the one shown from now on."""
    at, since = t["data"]["at"]
    now = min(time.time(), t["deadline"])
    t["data"]["questions"][at]["seconds"] += max(0, round(now - since, 1))
    t["data"]["at"] = [i, now]


def _answer(text) -> str:
    if not isinstance(text, str) or len(text) > MAX_ANSWER:
        raise TestError(f"An answer can have up to {MAX_ANSWER} characters.")
    return text


def save(test_id: int, i: int, answer=None, choice=None, clear: bool = False) -> None:
    """Keep what is in the editor (or the option chosen), and note that this question is on the screen."""
    with _lock:
        t = _open(test_id)
        q = _question(t, i)
        if q["kind"] == "quiz":
            if clear:
                q["choice"] = None
            elif choice in (0, 1, 2, 3):
                q["choice"] = choice
        elif answer is not None:
            q["draft"] = _answer(answer)
        _clock(t, i)
        _write(t)


def language(test_id: int, i: int, lang: str, answer=None) -> dict:
    """Answer a question in another language. What was written in the old one is kept, and questions
    not begun yet open in the new one."""
    save(test_id, i, answer=answer)
    with _lock:
        t = _open(test_id)
        d, q = t["data"], _question(t, i)
        if q["kind"] == "quiz" or lang not in bank.languages(p := bank.problem(q["slug"])):
            raise TestError("This question cannot be answered in that language.")
        q.setdefault("drafts", {})[_lang(q)] = q["draft"]
        q["lang"], q["draft"] = lang, q["drafts"].get(lang) or bank.starter(p, d["answer"], lang)
        if lang != "sql":
            d["lang"] = lang
            for other in d["questions"]:
                if other["kind"] in ("quiz", "sql") or other is q or other["tries"] or lang not in bank.languages(p := bank.problem(other["slug"])):
                    continue
                if other["draft"] == bank.starter(p, d["answer"], _lang(other)):
                    other["lang"], other["draft"] = lang, bank.starter(p, d["answer"], lang)
        _write(t)
    return current()


def note(test_id: int, what: str) -> None:
    """The page was left, or something large was pasted."""
    if what in ("away", "pastes"):
        with _lock:
            t = _open(test_id)
            t["data"][what] += 1
            _write(t)


def run(test_id: int, i: int, answer: str, own_input: str | None = None) -> dict:
    """Run an answer on the sample cases, or on the learner's own input (programs only)."""
    save(test_id, i, answer=answer)
    t = _open(test_id)
    q = _question(t, i)
    if q["kind"] == "quiz":
        raise TestError("There is nothing to run here.")
    p, how, lang = bank.problem(q["slug"]), t["data"]["answer"], _lang(q)
    if own_input is not None:
        from . import sandbox

        if bank.is_sql(p) or how != "stdin":
            raise TestError("Your own input works only where a program reads it.")
        with _run_slot():
            rows, problem = sandbox.run_cases(answer, [own_input[:1_000_000]], how="stdin", limit=langs.LIMITS[lang], max_output=20_000,
                                              plan=langs.plan(lang, how, p, answer) if lang != "python" else None)
        if not rows:
            raise TestError(problem, 503)
        r = rows[0]
        return {"own": True, "got": r["stdout"], "error": bank.error_text(r["stderr"], lang, r["exit"]) if r["exit"] and not r["timed_out"] else "",
                "build": bool(r.get("build")), "timed_out": r["timed_out"], "seconds": r["seconds"]}
    cases = bank.samples(p)
    with _run_slot():
        rows, problem = bank.check(p, answer, cases, how, lang)
    if not rows:
        raise TestError(problem, 503)
    if rows[0]["build"]:   # it did not compile: said once, not per case
        rows = rows[:1]
    return {"own": False, "cases": [{**r, "got": _printed(r["got"], how, p, lang), "stdout": r["stdout"][:4000]} for r in rows]}


def _printed(got, how: str, p, lang: str) -> object:
    if bank.is_sql(p):
        return {"columns": got["columns"], "rows": got["rows"][:50]} if isinstance(got, dict) else None
    return (got if how == "stdin" else langs.literal(got, lang))[:4000]


def _graded(q: dict, answer: str, how: str, lang: str) -> dict:
    """One answer against the hidden cases."""
    p = bank.problem(q["slug"])
    cases = bank.hidden(q["slug"])
    with _run_slot():
        rows, problem = bank.check(p, answer, cases, how, lang)
    if not rows:
        raise TestError(problem, 503)
    out = {"at": time.time(), "answer": answer, "lang": lang, "build": rows[0]["error"] if rows[0]["build"] else "", "ok": [r["ok"] for r in rows], "slow": [r["timed_out"] for r in rows],
           "groups": [c["group"] for c in cases]}
    miss = next(((c, r) for c, r in zip(cases, rows) if not r["ok"] and c["group"] == "correct"), None)
    if miss and not out["build"]:   # one failed case, shown when the test is over
        c, r = miss
        out["miss"] = {"input": json.dumps(c["args"])[:1500] if bank.is_sql(p) else bank.to_input(p.PARAMS, c["args"])[:1500] if how == "stdin"
                       else _arguments(p, c["args"], lang)[:1500],
                       "expected": (json.dumps(c["expected"]["rows"]) if bank.is_sql(p) else bank.to_output(p.RETURNS, c["expected"]) if how == "stdin"
                                    else langs.literal(c["expected"], lang))[:800],
                       "got": "ran out of time" if r["timed_out"] else r["error"][-600:] or (
                           json.dumps(r["got"]["rows"]) if isinstance(r["got"], dict) else r["got"] if how == "stdin" else langs.literal(r["got"], lang))[:800]}
    return out


def fraction(x: dict | None, speed_counts: bool) -> float:
    """The share of the points: the large cases carry 40 % where speed is part of the problem."""
    if not x:
        return 0.0
    def share(group):
        hits = [ok for ok, g in zip(x["ok"], x["groups"]) if group in (g, "")]
        return sum(hits) / len(hits) if hits else 0.0
    return (1 - FAST_SHARE) * share("correct") + FAST_SHARE * share("fast") if speed_counts else share("")


def _speed_counts(q: dict) -> bool:
    return hasattr(bank.problem(q["slug"]), "slow")


def submit(test_id: int, i: int, answer: str) -> dict:
    save(test_id, i, answer=answer)
    t = _open(test_id)
    q = _question(t, i)
    if q["kind"] == "quiz":
        raise TestError("A choice is saved as you make it.")
    if len(q["tries"]) >= MAX_TRIES:
        raise TestError(f"You have used all {MAX_TRIES} submissions for this question.")
    feedback = t["data"]["feedback"]
    # nothing is run where nothing is told: it is graded when the test is over
    x = {"at": time.time(), "answer": answer, "lang": _lang(q), "ok": None} if feedback == "none" else _graded(q, answer, t["data"]["answer"], _lang(q))
    with _lock:
        t = _row("id = ?", test_id)
        if t["ended_at"]:
            raise TestError("This test is over.", 409, over=True)
        _question(t, i)["tries"].append(x)
        _write(t)
    return _told(x, feedback)


# --- the end ----------------------------------------------------------------------------------------

_grading: set = set()


def settle() -> None:
    """Hand in a test whose time is up, and grade one that ended without being graded."""
    t = _running()
    if t and time.time() > t["deadline"] + GRACE_SECONDS:
        finish(t["id"])
    t = _row("ended_at IS NOT NULL AND score IS NULL ORDER BY id DESC LIMIT 1")
    if t:
        _grade(t["id"])


def finish(test_id: int, sure: dict | None = None) -> dict:
    """End the test and return its result. `sure` is question number -> 1 (guessing) to 3 (certain)."""
    with _lock:
        t = _row("id = ?", test_id)
        if not t:
            raise TestError("There is no such test.", 404)
        if not t["ended_at"]:
            _clock(t, t["data"]["at"][0])
            t["ended_at"] = min(time.time(), t["deadline"])
            for i, q in enumerate(t["data"]["questions"]):
                v = (sure or {}).get(str(i))
                q["sure"] = v if v in (1, 2, 3) else 2
            _write(t)
    return _grade(test_id)


def _grade(test_id: int) -> dict:
    """Grade what is not graded yet, then score, record and report, once."""
    key = (str(workspace_dir()), test_id)
    with _lock:
        t = _row("id = ?", test_id)
        if t["score"] is not None:
            return result(test_id)
        if key in _grading:
            raise TestError("Your answers are being checked. Look again in a moment.", 409, wait=True)
        _grading.add(key)
    try:
        d = t["data"]
        got = most = 0.0
        for q in d["questions"]:
            if q["kind"] == "quiz":
                q["right"] = q["choice"] is not None and q["order"][q["choice"]] == 0
                q["points"] = QUIZ_POINTS if q["right"] else -QUIZ_POINTS / 4 if d["negative"] and q["choice"] is not None else 0
                most += QUIZ_POINTS
            else:
                p = bank.problem(q["slug"])
                last = q["tries"][-1]["answer"] if q["tries"] else bank.starter(p, d["answer"], _lang(q))
                if q["draft"].strip() and q["draft"].strip() != last.strip():
                    q["tries"].append(_graded(q, q["draft"], d["answer"], _lang(q)) | {"handed_in": True})
                if d["feedback"] == "none":   # only the last one counts there
                    q["tries"] = q["tries"][-1:]
                q["tries"] = [x if x["ok"] is not None else _graded(q, x["answer"], d["answer"], x.get("lang") or _lang(q)) for x in q["tries"]]
                speed = _speed_counts(q)
                q["best"] = max(q["tries"], key=lambda x: (fraction(x, speed), x["at"]), default=None)
                q["points"] = round(POINTS[p.LEVEL] * fraction(q["best"], speed))
                most += POINTS[p.LEVEL]
            got += q["points"]
        t["score"] = max(0.0, round(100 * got / most, 1))
        _write(t)
        _record(d)
        folder = workspace_dir() / "online-tests"
        folder.mkdir(exist_ok=True)
        (folder / f"test-{test_id}.md").write_text(_report(t), encoding="utf-8")
    finally:
        with _lock:
            _grading.discard(key)
    return result(test_id)


def _record(d: dict) -> None:
    """Every answered question becomes an ordinary graded attempt on its topic."""
    from . import tools
    from .scheduling import resolve_review_ref

    for q in d["questions"]:
        quiz = q["kind"] == "quiz"
        if (q["choice"] is None) if quiz else (not q["best"]):
            continue   # not reached: that says something about pace, not about the topic
        topic = bank.quiz()[q["slug"]]["topic"] if quiz else bank.problem(q["slug"]).TOPIC
        conn = _conn()
        try:
            ref = resolve_review_ref(conn, topic)[0]
            row = conn.execute("SELECT pillar FROM curriculum WHERE concept = ?", (ref or topic,)).fetchone()
        finally:
            conn.close()
        share = float(q["right"]) if quiz else fraction(q["best"], _speed_counts(q))
        if not quiz and share < 0.75:   # right but too slow has not shown the topic, which is the quick way
            share = min(share, 0.4)
        tools.record_attempt(row["pillar"] if row else "Coding tests", "recall" if quiz else "debugging" if q["kind"] == "fix" else "application",
                             topic, q["sure"], share >= tools.PASS_THRESHOLD, seconds=q["seconds"], score=share,
                             answer_type="choice" if quiz else "code", item_grader="choice" if quiz else "hidden_tests",
                             item_content=f"online_test:{q['slug']}")


def result(test_id: int) -> dict:
    """A finished test with everything open: answers, solutions and where the time went."""
    t = _row("id = ?", test_id)
    if not t or t["score"] is None:
        raise TestError("There is no such result.", 404)
    d, out = t["data"], []
    for i, q in enumerate(d["questions"]):
        if q["kind"] == "quiz":
            item = bank.quiz()[q["slug"]]
            out.append({"n": i, "kind": "quiz", "points": q["points"], "of": QUIZ_POINTS, "q": item["q"], "code": item["code"], "right": q["right"],
                        "chose": item["options"][q["order"][q["choice"]]] if q["choice"] is not None else None,
                        "answer": item["options"][0], "why": item["why"], "own": q["slug"] if q["slug"].startswith("own-") else "", "seconds": q["seconds"]})
            continue
        p, x = bank.problem(q["slug"]), q["best"]
        solution, solved_in = bank.solution(p, d["answer"], (x or {}).get("lang") or _lang(q))
        groups = {}
        for g in ("correct", "fast"):
            marks = [ok for ok, k in zip(x["ok"], x["groups"]) if k == g] if x else []
            groups[g] = [sum(marks), len(marks)]
        out.append({"n": i, "kind": q["kind"], "title": p.TITLE, "level": p.LEVEL, "topic": p.TOPIC, "points": q["points"], "of": POINTS[p.LEVEL],
                    "statement": p.STATEMENT, "minutes": p.MINUTES, "seconds": q["seconds"], "tries": len(q["tries"]), "sure": q["sure"], **groups,
                    "speed": _speed_counts(q), "slow": bool(x and any(x["slow"])), "answer": x["answer"] if x else "", "miss": x.get("miss") if x else None,
                    "idea": p.IDEA, "own": q["slug"] if q["slug"].startswith("own-") else "", "solution": solution, "build": x.get("build", "") if x else "",
                    "language": langs.NAMES.get((x or {}).get("lang") or _lang(q), "SQL"), "solution_language": langs.NAMES.get(solved_in, "SQL")})
    return {"id": test_id, "format": t["format"], "name": d["name"], "like": d["like"], "score": t["score"], "started_at": t["started_at"],
            "used": round(t["ended_at"] - t["started_at"]), "minutes": d["minutes"], "away": d["away"], "pastes": d["pastes"],
            "answer": d["answer"], "questions": out, "advice": _advice(d, out)}


def _advice(d: dict, questions: list[dict]) -> list[str]:
    """What cost points, beyond not knowing the topic: only what the numbers show."""
    out = []
    code = [q for q in questions if q["kind"] != "quiz"]
    empty = [q for q in code if not q["tries"]]
    longest = max(code, key=lambda q: q["seconds"], default=None)
    if empty and longest and longest["seconds"] > 0.5 * 60 * d["minutes"]:
        out.append(f"“{longest['title']}” took {longest['seconds'] / 60:.0f} of {d['minutes']} minutes, and {len(empty)} coding question"
                   f"{'s' if len(empty) > 1 else ''} had no answer. A simple version of every question first scores more than one perfect answer.")
    elif empty:
        out.append(f"{len(empty)} coding question{'s' if len(empty) > 1 else ''} had no answer. Hidden cases give part of the points, so hand in even a slow or partial version.")
    slow = [q for q in code if q["speed"] and q["correct"][1] and q["correct"][0] == q["correct"][1] and q["fast"][0] < q["fast"][1]]
    if slow:
        out.append("Right but too slow: " + ", ".join(f"“{q['title']}”" for q in slow) + ". Read the limits before you write: with 100 000 entries, a loop inside a loop is out.")
    broken = [q for q in code if q["build"]]
    if broken:
        out.append("Did not compile: " + ", ".join(f"“{q['title']}”" for q in broken) + ". That scores nothing, so press Run once before you hand in, even with a minute left.")
    corner = [q for q in code if 0 < q["correct"][0] < q["correct"][1]]
    if corner:
        out.append("Corner cases cost points in " + ", ".join(f"“{q['title']}”" for q in corner) + ". Before you submit, try the smallest input, equal values, and both ends.")
    wrong = [q for q in questions if q["kind"] == "quiz" and q["chose"] is not None and not q["right"]]
    if d["negative"] and len(wrong) >= 3:
        out.append(f"{len(wrong)} wrong choices took away {len(wrong) * QUIZ_POINTS / 4:g} points. Leave a question where you cannot rule out at least one or two options.")
    return out


def results(limit: int = 30) -> list[dict]:
    conn = _conn()
    try:
        rows = conn.execute("SELECT id, started_at, score, data FROM online_tests WHERE score IS NOT NULL ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    finally:
        conn.close()
    return [{"id": r["id"], "started_at": r["started_at"], "score": r["score"], "name": json.loads(r["data"])["name"]} for r in rows]


def _report(t: dict) -> str:
    """For the tutor: what was asked, what they wrote, and what went wrong."""
    d = t["data"]
    lines = [f"# Online test {t['id']}: {d['name']}", "", f"Score {t['score']:g} of 100, in {(t['ended_at'] - t['started_at']) / 60:.0f} of {d['minutes']} minutes. "
             f"Left the page {d['away']} times, {d['pastes']} large pastes. Already recorded and scheduled: do not grade it again."]
    for i, q in enumerate(d["questions"], 1):
        if q["kind"] == "quiz":
            item = bank.quiz()[q["slug"]]
            chose = item["options"][q["order"][q["choice"]]] if q["choice"] is not None else "nothing"
            lines += ["", f"## {i}. {'right' if q['right'] else 'WRONG' if q['choice'] is not None else 'left out'} (choice, {item['topic']})", item["q"]]
            lines += ["```python", item["code"], "```"] if item["code"] else []
            lines += [f"Right: {item['options'][0]}. They chose: {chose}. {item['why']}"]
            continue
        p, x = bank.problem(q["slug"]), q["best"]
        lines += ["", f"## {i}. {p.TITLE} ({q['points']} of {POINTS[p.LEVEL]} points, level {p.LEVEL} of 4, {p.TOPIC})", "", p.STATEMENT, "", *(f"- {line}" for line in getattr(p, "LIMITS", []))]
        if bank.is_sql(p):
            lines.append(p.SCHEMA.strip())
        elif d["answer"] == "stdin":
            lines += ["Input: " + "; ".join(bank.input_format(p)) + ". " + bank.output_format(p)]
        else:
            lines.append(f"To fill in: `{langs.signature(p, (x or {}).get('lang') or _lang(q))}`")
        lines.append(f"\n{q['seconds'] / 60:.0f} minutes (about {p.MINUTES} expected), {len(q['tries'])} submissions, confidence {q['sure']} of 3.")
        if not x:
            lines.append("No answer: they wrote nothing for this question.")
        else:
            for g, name in (("correct", "corner and small cases"), ("fast", "large cases")):
                marks = [ok for ok, k in zip(x["ok"], x["groups"]) if k == g]
                lines.append(f"{name}: {sum(marks)} of {len(marks)} passed" + (", some ran out of time" if g == "fast" and any(x["slow"]) else ""))
            if x.get("miss"):
                lines += ["A case that failed:", "```", x["miss"]["input"], f"expected: {x['miss']['expected']}", f"got: {x['miss']['got']}", "```"]
            if x.get("build"):
                lines += ["It did not compile:", "```", x["build"], "```"]
            lines += [f"Their answer, in {langs.NAMES.get(x.get('lang') or _lang(q), 'SQL')} (speak about it in that language):", "```", x["answer"].rstrip(), "```"]
        lines.append(f"Reference idea (ours, not theirs: let them find it): {p.IDEA}")
    return "\n".join(lines) + "\n"


def block(for_agent: bool = False) -> str:
    """For the tutor: a running test, and how the last ones went. An outside agent also learns where
    tests are taken, and gets real file paths."""
    t = _running()
    out = []
    if t and time.time() < t["deadline"]:
        out.append(f"[online test running — “{t['data']['name']}”, {(t['deadline'] - time.time()) / 60:.0f} minutes left. Do not help with anything "
                   "that could be one of its questions; say you will go through it together afterwards]")
    last = results(3)
    if last:
        out.append("[online tests — " + "; ".join(f"{time.strftime('%Y-%m-%d', time.localtime(r['started_at']))} “{r['name']}” {r['score']:g} of 100 "
                                                  f"(/workspace/online-tests/test-{r['id']}.md)" for r in last) + "]")
    if for_agent:
        out.append("[timed tests like HackerRank, CodeSignal or Codility: the learner takes them with `eklavya online-test`, "
                   "or at /test in the app; go through the report with them afterwards]")
        return real_paths("\n".join(out))
    return "\n".join(out)
