"""New questions for online tests, written by the tutor's model for one learner, so the bank does not
run out.

A wrong hidden case would count a right answer as wrong, so nothing a model writes is taken on trust.
A problem enters the learner's tests only if:
- its cases have the promised types, and its solution answers all of them quickly
- a plain slow method gives the same answers on the small cases and, from level 3 on, is stopped by the large ones
- typical mistakes are caught by a hidden case
- a second model, which sees only what the learner will see, writes a solution that passes everything
Code from a model runs only in the sandbox, never in the app. What passed is stored as data.
"""

from __future__ import annotations

import ast
import contextvars
import functools
import json
import logging
import math
import random
import re
import threading
import time
import zlib
from types import SimpleNamespace

from . import config, sandbox
from . import test_bank as bank
from . import test_langs as langs
from .db import connect

_log = logging.getLogger(__name__)

KINDS = {"code": "Coding", "sql": "SQL", "fix": "Repair code (Python)", "ml": "Machine learning by hand", "quiz-cs": "Multiple choice: programming", "quiz-ml": "Multiple choice: machine learning"}
MINUTES = {1: 9, 2: 13, 3: 18, 4: 24}
ATTEMPTS = 5          # tries per problem before giving up
PER_DAY = 12          # problems asked for in a day: each takes several long model answers
MAX_BYTES = 6_000_000
QUICK = 0.25          # the share of the time limit the reference may use
# names the four languages, or our own code around an answer, use themselves
TAKEN = set("""in is if else for while do new this class public static void int long float double char byte short boolean string final return switch case default
break continue try catch throw def lambda and or not from import as pass with yield global del let const var function typeof delete export extends super enum
auto bool true false null none template typename namespace using struct union signed unsigned operator private protected friend virtual inline register
max min sort swap count find map set list array vector stack queue move next prev end begin data size left right args lines at word row result line solution""".split())
TYPES = {f"{t}{b}" for t in ("int", "float", "str") for b in ("", "[]")} | {"int[][]", "float[][]", "bool"}

_TABLE = """CREATE TABLE IF NOT EXISTS own_questions (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, level INTEGER NOT NULL, topic TEXT NOT NULL,
    created_at REAL NOT NULL, dropped INTEGER NOT NULL DEFAULT 0, data BLOB NOT NULL)"""


class Refused(Exception):
    """Why a draft was not good enough, in words its author can use to repair it."""


# --- what is stored ---------------------------------------------------------------------------------

def _conn():
    conn = connect()
    conn.execute(_TABLE)
    return conn


def _rows(where: str, *args) -> list[dict]:
    conn = _conn()
    try:
        return [dict(r) for r in conn.execute(f"SELECT id, kind, title, level, topic, created_at, dropped FROM own_questions WHERE {where} ORDER BY id", args)]
    finally:
        conn.close()


def slugs() -> list[str]:
    return [f"own-{r['id']}" for r in _rows("dropped = 0 AND kind NOT LIKE 'quiz%'")]


@functools.lru_cache(maxsize=16)
def _load(db: str, slug: str) -> dict:
    conn = _conn()
    try:
        r = conn.execute("SELECT data FROM own_questions WHERE id = ?", (slug.removeprefix("own-"),)).fetchone()
    finally:
        conn.close()
    if not r:
        raise KeyError(slug)
    return json.loads(zlib.decompress(r["data"]))


def problem(slug: str):
    """A stored problem, with the same names as a file of the bank."""
    return SimpleNamespace(**_load(str(config.DB_PATH), slug))


def quiz() -> dict[str, dict]:
    """Multiple-choice questions, also the dropped ones: an old test may still show them."""
    return {f"own-{r['id']}": {**_load(str(config.DB_PATH), f"own-{r['id']}"), "dropped": bool(r["dropped"])} for r in _rows("kind LIKE 'quiz%'")}


def _store(kind: str, title: str, level: int, topic: str, data: dict) -> str:
    blob = zlib.compress(json.dumps(data).encode())
    conn = _conn()
    try:
        cur = conn.execute("INSERT INTO own_questions(kind, title, level, topic, created_at, data) VALUES(?, ?, ?, ?, ?, ?)",
                           (kind, title, level, topic, time.time(), blob))
        conn.commit()
        return f"own-{cur.lastrowid}"
    finally:
        conn.close()


def drop(slug: str) -> None:
    """The learner found something wrong with a question: it is never asked again."""
    conn = _conn()
    try:
        conn.execute("UPDATE own_questions SET dropped = 1 WHERE id = ?", (str(slug).removeprefix("own-"),))
        conn.commit()
    finally:
        conn.close()


# --- what the models are told -----------------------------------------------------------------------

_FORM = """Answer only with these sections, each between its tags, without Markdown fences:
{sections}"""

_CODE = """You write one original problem for a timed online coding test, as companies use before an interview.

Kind: {what}
Topic: {topic}
Level {level} of 4 ({about}).
{avoid}
The statement is short and plain, with an everyday setting, and leaves no question open: say what happens with ties, empty
input, repeats and order, and whether positions count from 0. The answer is one value of a fixed type, and for every input
exactly one answer is right. Write for people who use Python, Java, C++ or JavaScript: name no language and no built-in
function. Put names of parameters in `backticks`. Do not name the technique. The title has two to five words.
The statement is plain sentences in short paragraphs: no Markdown apart from the backticks, no examples in it (they come from
the samples), no remark that the answer is unique.

<title>...</title>
<params>JSON list of [name, type]. Types: int, float, str, bool, int[], float[], str[], int[][], float[][]. int[][] is a table: all rows have the same length above 0 (a list of pairs is fine, a list of lists of different lengths is not). One to four; plain lower-case names that are no reserved word in any of the four languages</params>
<returns>one of the same types</returns>
<statement>...</statement>
<limits>JSON list of short lines: the size and range of every parameter. Whole numbers stay below 10^15. Text is printable ASCII without line breaks</limits>
<samples>JSON list with one or two argument lists</samples>
<why>one or two sentences: how the first sample's answer comes about</why>
<idea>two or three sentences for after the test: the way to see it, and the usual trap</idea>
<solution>Python, standard library only: def solution(...), clear and quick</solution>
<slow>{slow}</slow>
<wrong1>Python: def solution(...) with a mistake good candidates really make on this problem</wrong1>
<wrong2>Python: the same with a different mistake</wrong2>
<cases>Python with three functions. An argument list has one value per parameter, in order, such as [[3, 1, 2], 5]. edges() returns 6 to 10 small argument lists: the smallest input, ties, both ends, and what makes wrong1 and wrong2 fail. small(r) returns one random small argument list, using the random.Random `r`. big(r) returns a list of {big}. All obey the limits exactly</cases>"""

_ABOUT = {1: "a few minutes: careful reading, one loop", 2: "about twelve minutes: one idea or several rules", 3: "about eighteen minutes: a known technique in a new setting",
          4: "about twenty-five minutes: an efficient method that is not obvious"}

_SQL = """You write one original SQL question for a timed online test, as companies use before an interview. The database is SQLite.

Level {level} of 4 ({about}).
{avoid}
The title has two to five words. The statement is short and plain, names the columns of the result in order, and gives an ORDER BY that leaves no ties open.
Say what happens with NULL, missing rows and equal values where it matters.

<title>...</title>
<statement>... ending with a line `Columns: ...` and the order</statement>
<schema>one to three CREATE TABLE statements, only INTEGER, REAL and TEXT columns, each ended by a semicolon</schema>
<sample>JSON object: table name to list of rows, each row a list of values in the order of the columns, such as {{"items": [[1, "pen", 2.5]]}}; 3 to 8 rows per table; the result has at least two rows</sample>
<why>one or two sentences on the sample</why>
<idea>two or three sentences for after the test: the way to see it, and the usual trap</idea>
<solution>one SELECT query</solution>
<wrong1>one SELECT query with a mistake good candidates really make here</wrong1>
<wrong2>the same with a different mistake</wrong2>
<cases>Python with two functions. edges() returns a list of 5 to 8 objects like the sample (None for NULL): empty tables, NULLs, ties, and what makes wrong1 and wrong2 give another result. small(r) returns one random object like the sample, with few different values so that ties and gaps happen, using the random.Random `r`</cases>"""

_QUIZ = """You write multiple-choice questions for a timed online test, as companies use before an interview.
Area: {area}. Write 8 questions on at least 5 of these topics:
{topics}
{avoid}
Each takes under a minute, tests understanding and not trivia, and has exactly one right option that no expert would dispute.
The three wrong options are what people really get wrong, and nothing gives the
right one away: all four are about equally long, at most twelve words, and equally exact in tone. Some questions have a short piece of Python code.
Give JSON only: {{"questions": [{{"topic": "exactly one from the list", "q": "...", "code": "or empty", "options": ["the right one", "wrong", "wrong", "wrong"], "why": "one or two sentences"}}]}}"""

_SOLVE = """Solve this problem of an online test. Your answer runs on hidden cases, large ones included.
Follow the text exactly. {how}

{task}

Answer with exactly two sections:
<solution>the code only</solution>
<idea>two or three plain sentences for somebody who has just tried it: the way to see the problem, and one mistake that really gives wrong
results or is too slow here. Name no line of code and claim nothing you have not checked</idea>"""


def _model(solver: bool = False):
    """The author, or the solver: another provider if there is one, so they do not share blind spots."""
    from .fallback import build_fallback_chat_model, priority_order

    if not solver:   # without long thinking: a draft takes seconds instead of minutes, and the checks find its mistakes
        return build_fallback_chat_model(quick=True)
    order = priority_order(None)
    return build_fallback_chat_model(order[1] if len(order) > 1 else None)


def _ask(model, messages: list) -> str:
    from .session_extract import _text_of

    return _text_of(model.invoke(messages))


def _section(text: str, name: str) -> str:
    m = re.search(rf"<{name}>(.*)</{name}>", text, flags=re.S)
    if not m:
        raise Refused(f"The section <{name}> is missing.")
    return re.sub(r"\A```\w*\n|\n```\Z", "", m[1].strip("\n").strip() if name not in ("solution", "slow", "wrong1", "wrong2", "cases") else m[1].strip("\n").rstrip()) .strip("\n")


def _prose(text: str, name: str) -> str:
    """Plain paragraphs: the page shows `code`, and no other Markdown."""
    body = re.sub(r"^```\w*\n?", "", _section(text, name), flags=re.M)
    return re.sub(r"\n+[-*•] +", "\n\n", re.sub(r"\*\*(.+?)\*\*", r"\1", body)).strip()


def _json(text: str, name: str):
    body = _section(text, name)
    if name == "limits" and not body.lstrip().startswith("["):
        return [x.strip(" -*•\t") for x in body.split("\n") if x.strip(" -*•\t")]
    try:
        return json.loads(body)
    except ValueError as e:
        for written in (body, f"[{body}]"):   # as Python (None, 'text', a comma at the end), or without the outer brackets
            try:
                return json.loads(json.dumps(ast.literal_eval(written)))
            except (ValueError, SyntaxError, TypeError):
                pass
        raise Refused(f"<{name}> is not valid JSON: {e}") from None


# --- proving a problem ------------------------------------------------------------------------------

def _fits(v, t: str) -> bool:
    if t.endswith("[]"):
        ok = isinstance(v, list) and all(_fits(x, t[:-2]) for x in v)
        return ok and (not t.endswith("[][]") or not v or bool(v[0]) and len({len(x) for x in v}) == 1)   # a table has rows of one length
    if t == "str":
        return isinstance(v, str) and all(32 <= ord(c) < 127 for c in v)
    if t == "bool":
        return isinstance(v, bool)
    if isinstance(v, bool):
        return False
    return isinstance(v, int) and abs(v) < 2**53 if t == "int" else isinstance(v, (int, float)) and math.isfinite(v)


def _biggest(v) -> int:
    return max(map(_biggest, v), default=0) if isinstance(v, list) else abs(v) if isinstance(v, int) else 0


def _tidy(v, t: str):
    """Numbers as the text form shows them, so both forms of a question get the same input."""
    return [_tidy(x, t[:-2]) for x in v] if t.endswith("[]") else round(float(v), 6) if t == "float" else v


def _brief(v) -> str:
    text = json.dumps(v)
    return text if len(text) < 400 else text[:400] + "…"


_MAKE = """
import json, random, sys
import cases
r = random.Random(7)
out = {"edges": cases.edges(), "small": [cases.small(r) for _ in range(30)], "big": cases.big(r) if hasattr(cases, "big") else []}
json.dump(out, open(sys.argv[1], "w"))
"""


def _made_cases(source: str) -> dict:
    text, problem_ = sandbox.run_script({"cases.py": source, "make.py": _MAKE}, "make.py", timeout=30, max_output=4 * MAX_BYTES)
    if problem_:
        raise Refused(f"<cases> did not run:\n{problem_[-800:]}")
    made = json.loads(text)
    if not all(isinstance(made[k], list) for k in ("edges", "big")):
        raise Refused("edges() and big(r) must return lists.")
    return made


def _answers(p, code: str, cases: list[dict], what: str) -> list[dict]:
    rows, problem_ = bank.check(p, code, cases, "function")
    if not rows:
        raise Refused(f"{what} could not be run: {problem_[-500:]}")
    return rows


def _keep_what_catches(p, text: str, cases: list[dict]) -> list[tuple[int, str]]:
    """Of the spare random cases, turn eight into hidden ones, first of all those that catch the typical
    mistakes. A mistake that changes no answer at all is no mistake; one real one is needed."""
    tried, caught = [c for c in cases if c["group"] in ("correct", "spare")], []
    keep = []
    for name in ("wrong1", "wrong2"):
        code = _section(text, name)
        rows = _answers(p, code, tried, f"<{name}>")
        missed = [c for c, r in zip(tried, rows) if not r["ok"]]
        if missed:
            caught.append((len(tried) - len(missed), code))
            keep += [c for c in missed if c["group"] == "spare"][:2]
    if not caught:
        raise Refused("Neither <wrong1> nor <wrong2> gives a wrong result on any case, edge or random. Find an input by hand where they differ from <solution>, "
                      "and choose mistakes that change results.")
    keep += [c for c in tried if c["group"] == "spare" and c not in keep]
    for c in keep[:8]:
        c["group"] = "correct"
    return caught


def _checked_code(text: str, kind: str, level: int, topic: str) -> SimpleNamespace:
    p = SimpleNamespace(KIND="code", TITLE=_section(text, "title")[:60], LEVEL=level, TOPIC=topic, MINUTES=MINUTES[level], STATEMENT=_prose(text, "statement"),
                        PARAMS=_json(text, "params"), RETURNS=_section(text, "returns").strip(), LIMITS=_json(text, "limits"), SAMPLES=_json(text, "samples"),
                        WHY=_prose(text, "why"), IDEA=_prose(text, "idea"), ANSWERS={"python": _section(text, "solution") + "\n"})
    if not (isinstance(p.PARAMS, list) and 1 <= len(p.PARAMS) <= 4 and all(isinstance(x, list) and len(x) == 2 and re.fullmatch(r"[a-z][a-zA-Z0-9_]*", str(x[0])) and x[1] in TYPES for x in p.PARAMS)) or p.RETURNS not in TYPES:
        raise Refused(f"<params> or <returns> is not as asked. Allowed types: {', '.join(sorted(TYPES))}.")
    if not isinstance(p.LIMITS, list) or not all(isinstance(x, str) for x in p.LIMITS) or not isinstance(p.SAMPLES, list) or not 1 <= len(p.SAMPLES) <= 3:
        raise Refused("<limits> must be a list of texts and <samples> a list of one or two argument lists.")
    if taken := [x[0] for x in p.PARAMS if x[0].lower() in TAKEN]:
        raise Refused(f"Choose other names for these parameters, since a language uses them itself: {', '.join(taken)}.")
    p.PARAMS = [tuple(x) for x in p.PARAMS]
    if kind == "ml":
        p.ML = True
    timed = kind == "code" and level > 1
    made = _made_cases(_section(text, "cases"))
    for key in ("edges", "big"):   # one argument list where a list of them was asked for
        if len(made[key]) == len(p.PARAMS) > 1 and all(_fits(v, t) for v, (_, t) in zip(made[key], p.PARAMS)):
            made[key] = [made[key]]
    if len(p.PARAMS) == 1:   # one parameter: its value often comes without the list around it
        t = p.PARAMS[0][1]
        for many in (p.SAMPLES, made["edges"], made["small"], made["big"]):
            many[:] = [[a] if _fits(a, t) and not (isinstance(a, list) and len(a) == 1 and _fits(a[0], t)) else a for a in many]
    cases = [{"args": a, "group": g} for g, many in (("sample", p.SAMPLES), ("correct", made["edges"]), ("spare", made["small"]), ("fast", made["big"])) for a in many]
    for c in cases:
        if not isinstance(c["args"], list) or len(c["args"]) != len(p.PARAMS) or not all(_fits(v, t) for v, (_, t) in zip(c["args"], p.PARAMS)):
            raise Refused(f"This argument list does not have the types of <params>: {_brief(c['args'])}")
        c["args"] = [_tidy(v, t) for v, (_, t) in zip(c["args"], p.PARAMS)]
    if len(made["edges"]) < 5 or timed and not made["big"]:
        raise Refused("edges() must return at least 5 argument lists" + (" and big(r) at least one." if timed else "."))
    if len(json.dumps(cases)) > MAX_BYTES:
        raise Refused("The large cases are too large: keep them under 200 000 numbers together.")

    for c, r in zip(cases, _answers(p, p.ANSWERS["python"], cases, "<solution>")):
        if r["timed_out"] or r["error"] or not _fits(r["got"], p.RETURNS if p.RETURNS.count("[]") < 2 else p.RETURNS):
            raise Refused(f"<solution> fails for {_brief(c['args'])}: {'too slow' if r['timed_out'] else r['error'] or 'returned ' + _brief(r['got'])}")
        if r["seconds"] > QUICK * langs.LIMITS["python"]:
            raise Refused(f"<solution> needs {r['seconds']} seconds for a large case and must stay under {QUICK * langs.LIMITS['python']:g}.")
        c["expected"] = r["got"]
    wrong = _keep_what_catches(p, text, cases)
    p.CASES = cases = [c for c in cases if c["group"] != "spare"]
    small = [c for c in cases if c["group"] == "correct"]
    if len({json.dumps(c["expected"]) for c in small}) < (2 if p.RETURNS == "bool" else 4):
        raise Refused("Most hidden cases have the same answer, so a guess would pass. Vary edges() and small(r).")
    p.WIDE = [n for i, (n, _) in enumerate(p.PARAMS) if max(_biggest(c["args"][i]) for c in cases) >= 2**31] + (["return"] if max(_biggest(c["expected"]) for c in cases) >= 2**31 else [])

    if timed:
        rows = _answers(p, _section(text, "slow"), cases, "<slow>")
        miss = next((c for c, r in zip(cases, rows) if c["group"] != "fast" and not r["ok"]), None)
        if miss:
            raise Refused(f"<slow> and <solution> disagree for {_brief(miss['args'])}: <solution> gives {_brief(miss['expected'])}. One of them is wrong.")
        if any(r["timed_out"] for r in rows):
            p.slow = True
        elif level > 2:   # an easier problem may be about care alone
            took = ", ".join(f"{r['seconds']} s for {len(json.dumps(c['args'])):,} characters of input" for c, r in zip(cases, rows) if c["group"] == "fast")
            raise Refused(f"<slow> finishes the large cases ({took}) within {langs.LIMITS['python']:g} seconds. It needs some 10^9 steps to be stopped: big(r) should reach the upper limits "
                          "(up to 200 000 entries) in the worst order for <slow>. If the obvious method is fast anyway, choose another problem.")
    if kind == "fix":
        p.BROKEN = max(wrong)[1]   # the mistake that is harder to see
        p.STATEMENT += "\n\nThe code below should do this, but it has a bug. Repair it."
    return p


def _checked_sql(text: str, level: int, topic: str) -> SimpleNamespace:
    p = SimpleNamespace(KIND="sql", TITLE=_section(text, "title")[:60], LEVEL=level, TOPIC=topic, MINUTES=MINUTES[level], STATEMENT=_prose(text, "statement"),
                        SCHEMA=_section(text, "schema"), SAMPLE=_json(text, "sample"), WHY=_prose(text, "why"), IDEA=_prose(text, "idea"), QUERY=_section(text, "solution"))
    made, tables = _made_cases(_section(text, "cases")), re.findall(r"CREATE TABLE\s+(\w+)\s*\(", p.SCHEMA, flags=re.I)
    edges, small = made["edges"], made["small"]
    if len(edges) < 5 or not tables:
        raise Refused("edges() must return at least 5 objects, and <schema> must hold CREATE TABLE statements.")
    if not all(isinstance(e, dict) and set(e) <= set(tables) and all(isinstance(rows, list) for rows in e.values()) for e in [p.SAMPLE, *edges, *small]):
        raise Refused(f"The sample and every case must be an object from table name ({', '.join(tables)}) to a list of rows.")
    columns = {t: [c.strip().split()[0].lower() for c in body.split(",")] for t, body in re.findall(r"CREATE TABLE\s+(\w+)\s*\(([^;]*)\)", p.SCHEMA, flags=re.I)}
    def rows(e, t):   # a row may come as an object with the names of its columns
        return [[{k.lower(): v for k, v in x.items()}.get(c) for c in columns.get(t, [])] if isinstance(x, dict) else x for x in e.get(t, [])]
    p.CASES = [{"args": {t: rows(e, t) for t in tables}, "group": g} for g, e in [("sample", p.SAMPLE), *(("correct", e) for e in edges), *(("spare", e) for e in small)]]
    p.SAMPLE = p.CASES[0]["args"]
    for c, r in zip(p.CASES, _answers(p, p.QUERY, p.CASES, "<solution>")):
        if r["error"] or not isinstance(r["got"], dict):
            raise Refused(f"<solution> fails for {_brief(c['args'])}: {r['error']}")
        c["expected"] = r["got"]
    _keep_what_catches(p, text, p.CASES)
    p.CASES = [c for c in p.CASES if c["group"] != "spare"]
    if len(p.CASES[0]["expected"]["rows"]) < 2 or len({json.dumps(c["expected"]["rows"]) for c in p.CASES}) < 4:
        raise Refused("The sample's result needs at least two rows, and the cases must have different results.")
    return p


def as_text(p, lang: str) -> str:
    """The question as the learner sees it, for the model that solves it unseen."""
    if bank.is_sql(p):
        want = p.CASES[0]["expected"]
        return f"{p.STATEMENT}\n\n{p.SCHEMA}\n\nExample rows: {json.dumps(p.SAMPLE)}\nExpected: {json.dumps(want['rows'])}\n{p.WHY}"
    lines = [p.STATEMENT, "", "Fill in: " + langs.signature(p, lang), "Limits:", *(f"- {x}" for x in p.LIMITS)]
    lines.append(f"- {langs.LIMITS[lang]:g} seconds for each case")
    for c in p.CASES:
        if c["group"] == "sample":
            lines += ["Example: " + ", ".join(f"{n} = {langs.literal(v, lang)}" for (n, _), v in zip(p.PARAMS, c["args"])) + " -> " + langs.literal(c["expected"], lang)]
    return "\n".join([*lines, p.WHY])


def _solved_unseen(p, model, lang: str) -> None:
    from langchain_core.messages import HumanMessage

    how = ("Write one SELECT query for SQLite." if bank.is_sql(p) else f"Write in {langs.NAMES[lang]}, with the standard library only."
           + {"java": " Give the whole file: imports, then `class Solution` with the method.", "cpp": " Give the whole file, with its includes and `using namespace std;`, but no main."}.get(lang, " Give the function `solution`."))
    said = _ask(model, [HumanMessage(content=_SOLVE.format(how=how, task=as_text(p, lang)))])
    code = _section(said, "solution") + "\n"
    rows, problem_ = bank.check(p, code, p.CASES, "function", lang)
    if not rows:
        raise Refused(f"The second solution could not be run: {problem_[-300:]}")
    for c, r in zip(p.CASES, rows):
        if not r["ok"]:
            raise Refused(f"Another engineer, who saw only the statement, limits and samples, got a different result for {_brief(c['args'])}. Expected here: {_brief(c['expected'])}. "
                          f"Theirs: {'too slow' if r['timed_out'] else r['error'][-400:] or _brief(r['got'])}. If the statement allows their reading, make it exact; if your solution is wrong, repair it.")
    if not bank.is_sql(p) and lang != "python":
        p.ANSWERS[lang] = code
    if "<idea>" in said:   # from the one whose solution was just proved, who also had time to think
        p.IDEA = _prose(said, "idea")


def _titles() -> str:
    titles = [bank.problem(s).TITLE for s in bank.slugs()] + [f"{p.TITLE} ({p.IDEA[:110]}…)" for p in map(problem, slugs())]
    return "These exist already. Choose another idea, not only another story: " + "; ".join(titles) + "."


def write(kind: str, level: int, topic: str, lang: str = "python", author=None, solver=None, say=lambda step: None) -> str:
    """Write, prove and store one problem. Returns its slug; raises Refused if every draft fell short."""
    from langchain_core.messages import AIMessage, HumanMessage

    author, solver = author or _model(), solver or _model(solver=True)
    lang = lang if kind != "fix" and lang in langs.available() else "python"
    if kind == "sql":
        prompt = _SQL.format(level=level, about=_ABOUT[level], avoid=_titles())
    else:
        timed = kind == "code" and level > 1
        what = {"code": "a function that computes an answer", "fix": "a small function with one precise task; its wrong1 becomes the code a candidate must repair, so make wrong1 look right at first sight, with one or two real bugs",
                "ml": "one part of a well-known machine learning method written by hand, without libraries; every step fixed by the statement (starting values, ties, order, division by zero), so that all right answers agree within 0.0001"}[kind]
        prompt = _CODE.format(what=what, topic=topic, level=level, about=_ABOUT[level], avoid=_titles(),
                              slow="Python: def solution(...), right but with the obvious slow method: it needs far over 4 seconds for the large cases" if timed else "leave empty",
                              big="one or two large argument lists at the upper limits (up to 200 000 entries together), random or built, on which the slow method cannot finish" if timed else "one argument list near the upper limits, at most 50 000 entries")
    messages, last = [HumanMessage(content=prompt)], "no draft"
    for n in range(ATTEMPTS):
        say(f"Writing a problem{f', draft {n + 1}' if n else ''}")
        text = _ask(author, messages)
        try:
            say("Checking its solution and its hidden cases")
            p = _checked_sql(text, level, topic) if kind == "sql" else _checked_code(text, kind, level, topic)
            say("A second model solves it from the text alone")
            _solved_unseen(p, solver, lang)
        except (Refused, TypeError, ValueError, KeyError, IndexError, AttributeError) as e:
            last = str(e) if isinstance(e, Refused) else f"Something does not have the promised form ({type(e).__name__}: {e})."
            _log.info("a draft problem was refused: %s", last[:300])
            if n == 2:   # three repairs of one idea did not help: a new idea
                messages = [HumanMessage(content=f"{prompt}\n\nAn earlier problem, “{(re.findall('<title>(.*?)</title>', text) or [''])[0]}”, could not be repaired ({last[:200]}). Choose a different one.")]
                continue
            messages = [HumanMessage(content=prompt), AIMessage(content=text), HumanMessage(content=f"This draft was refused:\n{last}\n\nCorrect it and give all sections again, complete.")]
            continue
        return _store(kind, p.TITLE, level, topic, vars(p))
    raise Refused(last)


def write_quiz(area: str, author=None, solver=None, say=lambda step: None) -> list[str]:
    """Eight multiple-choice questions at once; only those a second model answers the same way are kept."""
    from langchain_core.messages import HumanMessage

    from .session_extract import _parse

    author, solver, known = author or _model(), solver or _model(solver=True), bank.quiz()
    topics = sorted({q["topic"] for q in known.values() if q["area"] == area})
    avoid = "These exist already: " + " | ".join(q["q"][:90] for q in known.values() if q["area"] == area)
    say("Writing eight questions")
    data = _parse(_ask(author, [HumanMessage(content=_QUIZ.format(area="machine learning" if area == "ml" else "programming and computer science", topics="\n".join(topics), avoid=avoid))])) or {}
    good = [q for q in data.get("questions") or [] if isinstance(q, dict) and q.get("topic") in topics and isinstance(q.get("options"), list) and len(q["options"]) == 4
            and len({str(o).strip() for o in q["options"]}) == 4 and str(q.get("q") or "").strip() and str(q.get("why") or "").strip()
            and len(str(q["options"][0])) <= max(20, 1.3 * max(len(str(o)) for o in q["options"][1:]))]   # the longest option would give it away
    if not good:
        raise Refused("The questions were not usable.")
    r = random.Random()
    orders = [r.sample(range(4), 4) for _ in good]
    sheet = "\n\n".join(f"{i}. {q['q']}\n{q.get('code') or ''}\n" + "\n".join(f"{'abcd'[k]}) {q['options'][o]}" for k, o in enumerate(order)) for i, (q, order) in enumerate(zip(good, orders)))
    say("A second model answers them without the key")
    told = _parse(_ask(solver, [HumanMessage(content="Answer these multiple-choice questions. Use \"none\" where no option or more than one is right.\n\n" + sheet
                                             + '\n\nGive JSON only: {"answers": {"0": "a", "1": "none"}}')])) or {}
    told = told.get("answers") if isinstance(told.get("answers"), dict) else {}
    kept = []
    for i, (q, order) in enumerate(zip(good, orders)):
        if str(told.get(str(i))).strip().lower() == "abcd"[order.index(0)]:
            item = {"area": area, "topic": q["topic"], "q": str(q["q"]).strip(), "code": str(q.get("code") or "").strip("\n"), "options": [str(o).strip() for o in q["options"]], "why": str(q["why"]).strip()}
            kept.append(_store(f"quiz-{area}", item["q"][:80], 1, item["topic"], item))
    if not kept:
        raise Refused("The two models did not agree on any question.")
    return kept


# --- asked for by the learner, or when the bank runs low --------------------------------------------

_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def weak_topic(kind: str) -> str:
    from .online_test import _history
    from .test_problems import _topics

    if kind in ("sql", "ml"):
        return _topics.SQL if kind == "sql" else _topics.ML
    topics = [v for k, v in vars(_topics).items() if k.isupper() and k not in ("SQL", "ML")]
    good = _history()[1]
    return min(topics, key=lambda t: good.get(t, 0.5) + random.random() * 0.4)


def status() -> dict:
    """For the page: is one being written, how did it go, and what there is."""
    asked = _asked()
    mine = [r for r in _rows("dropped = 0")]
    job = _jobs.get(str(config.paths().home)) or {"state": "idle"}
    return {**job, "written": len(mine), "new": sum(f"own-{r['id']}" not in asked for r in mine)}


def _asked() -> dict:
    from .online_test import _history

    return _history()[0]


def ready() -> bool:
    from .providers import configured_providers

    return bool(configured_providers())


def start(kind: str, level: int | None = None, count: int = 1) -> None:
    """Write questions in the background, one job at a time per learner."""
    from .online_test import TestError, last_language
    from .ratelimit import allow

    key = str(config.paths().home)
    if kind not in KINDS or level not in (None, 1, 2, 3, 4) or count not in (1, 2, 3):
        raise TestError("Choose what to write.")
    if not ready():
        raise TestError("Writing questions needs a model key. Add one to the `.env` file first.")
    with _lock:
        if (_jobs.get(key) or {}).get("state") == "writing":
            raise TestError("Ekalavya is already writing. Look again in a few minutes.", 409)
        if not all(allow("write:" + key, rate=PER_DAY, per=86400) for _ in range(count)):
            raise TestError(f"That is enough for today: up to {PER_DAY} new questions a day.", 429)
        job = _jobs[key] = {"state": "writing", "step": "Starting", "done": 0, "of": count, "kind": KINDS[kind]}
    lang = last_language()

    def go():
        failed = ""
        try:
            for n in range(count):
                def say(step, n=n):
                    job["step"] = (f"{n + 1} of {count}: " if count > 1 else "") + step
                try:
                    if kind.startswith("quiz-"):
                        job["done"] += len(write_quiz(kind[5:], say=say))
                    else:
                        lv = level or random.choice({"fix": [1, 2], "sql": [2, 3], "ml": [2, 3]}.get(kind, [2, 3, 3, 4]))
                        write(kind, min(lv, 2) if kind == "fix" else lv, weak_topic(kind), lang, say=say)
                        job["done"] += 1
                except Refused as e:
                    failed = str(e)
        except Exception:  # noqa: BLE001 — a background job never takes the server down
            _log.warning("writing a test question failed", exc_info=True)
            failed = "the model could not be reached"
        job["state"], job["failed"] = "done", failed
    threading.Thread(target=contextvars.copy_context().run, args=(go,), daemon=True, name="eklavya-write-test").start()


def refill(f: dict) -> None:
    """After a test: if one of its places has at most one question left the learner has not seen, write one more."""
    from .online_test import TestError

    asked = _asked()
    for kinds, low, high in f["coding"]:
        fits = [p for s in (*bank.slugs(), *slugs()) if s not in asked and bank.kind(p := bank.problem(s)) in kinds.split() and low <= p.LEVEL <= high]
        if len(fits) <= 1:
            kind = kinds.split()[0]
            break
    else:
        fresh = sum(q["area"] == f.get("area") and k not in asked for k, q in bank.quiz().items())
        if not f.get("quiz") or fresh >= f["quiz"]:
            return
        kind, low = f"quiz-{f['area']}", None
    try:
        if ready():
            start(kind, low)
    except TestError:
        pass   # one is being written already, or enough for today
