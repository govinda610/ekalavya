"""The problems of online tests. One problem is one Python file in test_problems/, so the same problem can
be asked in every platform's way: a program that reads input and prints, or a function to fill in.

A coding problem file has:
  TITLE, LEVEL (1 to 4), TOPIC (a curriculum idea), MINUTES, STATEMENT, LIMITS (list of lines)
  PARAMS   [(name, type)]; types: int, float, str, bool, int[], float[], str[], int[][], float[][]
  RETURNS  one of those types
  SAMPLES  argument lists the learner sees; WHY says how the first answer comes about
  IDEA     the way in, shown after the test
  solve    the reference; slow (optional): right but too slow, to prove that the big cases bite
  edges()  argument lists for the hidden cases; small(r) one random small one; big(r) the large ones
  BROKEN   (optional) code with a bug: the task is to repair it
An SQL problem has KIND = "sql", SCHEMA, QUERY (the reference), SAMPLE (rows by table), WHY, IDEA,
edges() and big(r), which return rows by table.
"""

from __future__ import annotations

import functools
import importlib
import json
import random
import re
import sqlite3
from pathlib import Path

FOLDER = Path(__file__).parent / "test_problems"
QUIZ = Path(__file__).parent / "data" / "test_quiz.json"
TIME_LIMIT = 4.0   # seconds for one case; the reference needs well under one


@functools.lru_cache(maxsize=None)
def problem(slug: str):
    if slug not in slugs():
        raise KeyError(slug)
    return importlib.import_module(f"eklavya.test_problems.{slug}")


@functools.lru_cache(maxsize=None)
def slugs() -> tuple[str, ...]:
    return tuple(sorted(p.stem for p in FOLDER.glob("*.py") if not p.stem.startswith("_")))


@functools.lru_cache(maxsize=None)
def quiz() -> dict[str, dict]:
    return {q["id"]: q for q in json.loads(QUIZ.read_text(encoding="utf-8"))}


def is_sql(p) -> bool:
    return getattr(p, "KIND", "code") == "sql"


def kind(p) -> str:
    return "sql" if is_sql(p) else "fix" if hasattr(p, "BROKEN") else "ml" if getattr(p, "ML", False) else "code"


# --- the plain-text form: how arguments are read and answers are printed ----------------------------

def _scalar(v) -> str:
    return ("true" if v else "false") if isinstance(v, bool) else (f"{v:.6f}" if isinstance(v, float) else str(v))


def to_input(params: list, args: list) -> str:
    """The arguments as the input of a program: a list has its length on the line before it."""
    out = []
    for (_, type_), v in zip(params, args):
        if type_.endswith("[][]"):
            out.append(f"{len(v)} {len(v[0]) if v else 0}")
            out += [" ".join(_scalar(x) for x in row) for row in v]
        elif type_ == "str[]":
            out += [str(len(v)), *v]
        elif type_.endswith("[]"):
            out += [str(len(v)), " ".join(_scalar(x) for x in v)]
        else:
            out.append(_scalar(v))
    return "\n".join(out) + "\n"


def to_output(type_: str, v) -> str:
    if type_.endswith("[][]"):
        return "\n".join(" ".join(_scalar(x) for x in row) for row in v)
    if type_ == "str[]":
        return "\n".join(v)
    if type_.endswith("[]"):
        return " ".join(_scalar(x) for x in v)
    return _scalar(v)


def input_format(p) -> list[str]:
    """What each line of the input holds, in words."""
    lines = []
    for name, type_ in p.PARAMS:
        if type_.endswith("[][]"):
            lines += ["one line with two whole numbers: the rows and the columns of `%s`" % name,
                      "then the rows, one per line, with spaces between the numbers"]
        elif type_ == "str[]":
            lines += [f"one line with a whole number: how many entries `{name}` has", "then the entries, one per line"]
        elif type_.endswith("[]"):
            lines += [f"one line with a whole number: how many numbers `{name}` has",
                      f"one line with the numbers of `{name}`, with spaces between them (an empty line if there are none)"]
        else:
            lines.append(f"one line with `{name}`")
    return lines


def output_format(p) -> str:
    t = p.RETURNS
    text = ("Print the rows, one per line, with spaces between the numbers." if t.endswith("[][]")
            else "Print the entries, one per line." if t == "str[]"
            else "Print the numbers on one line, with spaces between them." if t.endswith("[]")
            else "Print `true` or `false`." if t == "bool" else "Print the answer on one line.")
    return text + (" Answers within 0.0001 of the right one are accepted." if t.startswith("float") else "")


_PY = {"int": "int", "float": "float", "str": "str", "bool": "bool"}


def python_type(t: str) -> str:
    return _PY[t] if t in _PY else f"list[{python_type(t[:-2])}]"


def signature(p) -> str:
    return "def solution(%s) -> %s:" % (", ".join(f"{n}: {python_type(t)}" for n, t in p.PARAMS), python_type(p.RETURNS))


def reader(p) -> str:
    """The lines that read this problem's input and print what `solution` returns."""
    out, names = ["import sys", "", "lines = sys.stdin.read().split(\"\\n\")", "at = 0"], [n for n, _ in p.PARAMS]
    for name, t in p.PARAMS:
        cast = {"int": "int({})", "float": "float({})", "str": "{}", "bool": "{} == \"true\""}
        if t.endswith("[][]"):
            out += ["count_ = int(lines[at].split()[0])",
                    f"{name} = [[{cast[t[:-4]].format('x')} for x in line.split()] for line in lines[at + 1:at + 1 + count_]]",
                    "at += 1 + count_"]
        elif t == "str[]":
            out += [f"{name} = lines[at + 1:at + 1 + int(lines[at])]", f"at += 1 + len({name})"]
        elif t.endswith("[]"):
            out += [f"{name} = [{cast[t[:-2]].format('x')} for x in lines[at + 1].split()]", "at += 2"]
        else:
            out += [f"{name} = {cast[t].format('lines[at]')}", "at += 1"]
    call = f"solution({', '.join(names)})"
    t = p.RETURNS
    shown = (f"print(\"\\n\".join({call}))" if t == "str[]" else f"print(*{call})" if t.endswith("[]") and "[][]" not in t
             else f"for row in {call}:\n    print(*row)" if t.endswith("[][]")
             else f"print(str({call}).lower())" if t == "bool" else f"print({call})")
    return "\n".join(out + [shown]) + "\n"


def starter(p, how: str) -> str:
    """What the editor holds when the question opens."""
    if is_sql(p):
        return "-- Write one SELECT query (SQLite)\n"
    broken = getattr(p, "BROKEN", "").strip("\n")
    if broken:
        return broken + "\n" + ("" if how == "function" else "\n\n" + reader(p))
    if how == "function":
        return signature(p) + "\n    \n"
    return "import sys\n\n\ndef main():\n    \n\n\nmain()\n"


# --- cases and expected answers ---------------------------------------------------------------------

def _plain(v):
    """As JSON would give it back: tuples become lists."""
    return [_plain(x) for x in v] if isinstance(v, (list, tuple)) else v


def _sql_answer(p, rows: dict) -> dict:
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(p.SCHEMA)
        for table, data in rows.items():
            if data:
                db.executemany(f"INSERT INTO {table} VALUES({','.join('?' * len(data[0]))})", data)
        cur = db.execute(p.QUERY)
        return {"columns": [c[0] for c in cur.description], "rows": _plain(cur.fetchall())}
    finally:
        db.close()


def expected(p, args):
    return _sql_answer(p, args) if is_sql(p) else _plain(p.solve(*json.loads(json.dumps(args))))


def samples(p) -> list[dict]:
    """The cases the learner sees."""
    given = [p.SAMPLE] if is_sql(p) else p.SAMPLES
    return [{"args": a, "expected": expected(p, a), "group": "sample"} for a in given]


@functools.lru_cache(maxsize=2)
def hidden(slug: str) -> list[dict]:
    """The cases that count: "correct" ones (corner cases, small random ones) and "fast" ones (large).
    The same every time, so two tries at a problem can be compared."""
    p, r = problem(slug), random.Random(slug)
    small = [] if is_sql(p) else [p.small(r) for _ in range(5)]
    return ([{"args": a, "expected": expected(p, a), "group": "correct"} for a in p.edges() + small]
            + [{"args": a, "expected": expected(p, a), "group": "fast"} for a in p.big(r)])


# --- checking ---------------------------------------------------------------------------------------

def _close(a, b) -> bool:
    if isinstance(b, list):
        return isinstance(a, list) and len(a) == len(b) and all(map(_close, a, b))
    if isinstance(b, float) and not isinstance(a, bool) and isinstance(a, (int, float)):
        return abs(a - b) <= 1e-4 * max(1.0, abs(b))
    return a == b and isinstance(a, bool) == isinstance(b, bool)


def _same_text(type_: str, got: str, want: str) -> bool:
    """Line by line, ignoring only spaces at line ends and empty lines at the end, as the platforms do."""
    a = [x.rstrip() for x in got.rstrip().split("\n")]
    b = [x.rstrip() for x in want.rstrip().split("\n")]
    if not type_.startswith("float"):
        return a == b
    try:
        return len(a) == len(b) and all(_close([float(x) for x in g.split()], [float(x) for x in w.split()]) for g, w in zip(a, b))
    except ValueError:
        return False


def check(p, answer: str, cases: list[dict], how: str) -> tuple[list[dict], str]:
    """Run an answer on the cases. Returns ([{ok, got, error, stdout, timed_out, seconds}], problem)."""
    from . import sandbox

    how = "sql" if is_sql(p) else how
    given = [{"schema": p.SCHEMA, "rows": c["args"]} if how == "sql"
             else to_input(p.PARAMS, c["args"]) if how == "stdin" else c["args"] for c in cases]
    rows, problem_ = sandbox.run_cases(answer, given, how=how, limit=TIME_LIMIT)
    out = []
    for c, r in zip(cases, rows):
        crashed = r["exit"] != 0 and not r["timed_out"]
        got, ok = r["stdout"], False
        if how == "stdin":
            ok = not crashed and not r["timed_out"] and (
                c.get("expected") is None or _same_text(p.RETURNS, got, to_output(p.RETURNS, c["expected"])))
        elif not crashed and not r["timed_out"]:
            try:
                value = json.loads(r["result"])
            except ValueError:
                value, r["stderr"] = None, "Your answer could not be read. Return the type the question asks for."
            if how == "sql":
                ok = value is not None and (c.get("expected") is None or _close(value["rows"], c["expected"]["rows"]))
            else:
                ok = c.get("expected") is None or _close(value, c["expected"])
            got = value
        out.append({"ok": ok, "got": got, "error": error_text(r["stderr"]) if crashed or not ok else "",
                    "stdout": "" if how == "stdin" else r["stdout"], "timed_out": r["timed_out"], "seconds": r["seconds"]})
    return out, problem_


def error_text(text: str) -> str:
    """The traceback without the lines of our own caller."""
    lines = re.sub(r'"[^"\n]*/(solution\.(?:py|sql))"', r'"\1"', text.strip()).split("\n")
    at = next((i for i, x in enumerate(lines) if "solution.py" in x or "solution.sql" in x), None)
    return "\n".join((["Traceback (most recent call last):"] + lines[at:] if at else lines))[-2000:]
