"""`grade` is the one agent-facing grader. It must keep every tamper-proof property of the three
graders it dispatches to: the recorded verdict comes from the sandbox / checker / judge, bad tests
grade nobody, and missing inputs record nothing."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-grade-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import tools  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402

GOOD = "def is_even(n):\n    return n % 2 == 0"


@pytest.fixture(autouse=True)
def fresh_db():
    from eklavya import config
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    yield


def _attempt(detail):
    c = connect()
    row = c.execute("SELECT correct, ai_off, subject FROM attempts WHERE detail=?", (detail,)).fetchone()
    c.close()
    return row


def test_code_verdict_comes_from_the_sandbox():
    tools.grade("Python idioms", "debugging", "ok", "code", GOOD, 2,
                tests="assert is_even(4) and not is_even(3)", reference=GOOD)
    tools.grade("Python idioms", "debugging", "bad", "code", "def is_even(n):\n    return n % 2 == 1", 3,
                tests="assert is_even(4)", reference=GOOD)
    assert _attempt("ok")["correct"] == 1
    assert _attempt("bad")["correct"] == 0


def test_bad_tests_grade_nobody():
    out = tools.grade("Python idioms", "debugging", "broken", "code", "def f():\n    return 1", 2,
                      tests="assert f() == 2", reference="def f():\n    return 1")
    assert "SANITY CHECK FAILED" in out
    assert _attempt("broken") is None


def test_code_without_reference_or_tests_records_nothing():
    out = tools.grade("Python idioms", "debugging", "noref", "code", GOOD, 2, tests="assert is_even(2)")
    assert out.startswith("Not graded")
    assert _attempt("noref") is None


def test_deterministic_checker_decides_numeric_answers():
    tools.grade("Limits", "application", "right", "numeric", "0.5", 2, key="0.50", subject="maths")
    tools.grade("Limits", "application", "wrong", "numeric", "0.7", 2, key="0.5", subject="maths")
    assert _attempt("right")["correct"] == 1
    assert _attempt("wrong")["correct"] == 0
    assert _attempt("right")["subject"] == "maths"


def test_numeric_without_key_records_nothing():
    assert tools.grade("Limits", "application", "nokey", "numeric", "3", 2).startswith("Not graded")
    assert _attempt("nokey") is None


def test_assistance_flag_is_threaded_through():
    tools.grade("Python idioms", "debugging", "assisted", "code", GOOD, 2,
                tests="assert is_even(4)", reference=GOOD, ai_off=False)
    assert _attempt("assisted")["ai_off"] == 0


def test_rubric_without_judge_records_nothing(monkeypatch):
    from eklavya import verify
    monkeypatch.setattr(verify, "rubric_judge", lambda *a, **k: {"ok": False, "reason": "no judge"})
    out = tools.grade("Proofs", "derivation_proof", "induction", "proof", "by induction...", 2,
                      prompt="Prove 1+..+n = n(n+1)/2", reference="Induction on n.",
                      rubric='[{"id": "base", "description": "base case"}]', subject="maths")
    assert "nothing recorded" in out
    assert _attempt("induction") is None


def test_rubric_needs_reference_and_rubric():
    out = tools.grade("Proofs", "derivation_proof", "norubric", "proof", "x", 2, prompt="p", subject="maths")
    assert out.startswith("Not graded")


def test_unknown_answer_type_records_nothing():
    out = tools.grade("Python idioms", "debugging", "weird", "vibes", GOOD, 2)
    assert out.startswith("Not graded")
    assert _attempt("weird") is None
