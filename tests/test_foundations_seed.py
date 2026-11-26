"""The Foundations curriculum (tracks A-L) in the built-in seed, and concept bridges."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-foundations-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import config, seed_curriculum, subjects  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402

SEED_PATH = Path(seed_curriculum.__file__).parent / "data" / "seed_curriculum.json"
# The seed as it was before the Foundations curriculum was added (commit ec24c2c).
BASE_COMMIT = "ec24c2c"
PREFIX = "Foundations "


def _seed():
    return json.loads(SEED_PATH.read_text(encoding="utf-8"))


def _old_seed():
    try:
        out = subprocess.run(
            ["git", "show", f"{BASE_COMMIT}:src/eklavya/data/seed_curriculum.json"],
            cwd=SEED_PATH.parent, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git history for the pre-Foundations seed is not available")
    return json.loads(out)


def _pillar_name(entry):
    return entry["name"] if isinstance(entry, dict) else entry


def _prereqs(text):
    """Foundations prereqs are always stored as pipe-delimited exact names."""
    return [p.strip() for p in text.split("|") if p.strip()]


def _new_concepts():
    return [c for c in _seed()["concepts"] if c["pillar"].startswith(PREFIX)]


def _foundation_pillars():
    return [p for p in _seed()["pillars"] if isinstance(p, dict)]


@pytest.fixture()
def onboarded_db():
    db = config.DB_PATH
    if db.exists():
        db.unlink()
    init_db()
    Path(os.environ["EKLAVYA_PROFILE"]).write_text("# profile\n", encoding="utf-8")
    conn = connect()
    conn.execute("INSERT INTO pillars(name, is_custom, subject, seq) VALUES('Python Fundamentals', 1, 'coding', 2)")
    pid = conn.execute("SELECT id FROM pillars WHERE name='Python Fundamentals'").fetchone()["id"]
    conn.execute("INSERT INTO ratings(pillar_id, axis, subject, rating, confidence, first_seen) "
                 "VALUES(?, 'recall', 'coding', 900, 0.5, 'x')", (pid,))
    conn.execute("INSERT INTO curriculum(concept, prereqs, pillar, subject) "
                 "VALUES('Python basics', '', 'Python Fundamentals', 'coding')")
    conn.commit()
    yield conn
    conn.close()


def test_seeding_twice_adds_nothing(onboarded_db):
    conn = onboarded_db
    first = seed_curriculum.ensure_curriculum_seeded(conn)
    conn.commit()
    assert first["pillars"] >= 13 and first["concepts"] >= 100 and first["bridges"] >= 8
    second = seed_curriculum.ensure_curriculum_seeded(conn)
    assert second == {"pillars": 0, "concepts": 0, "ratings": 0, "bridges": 0}


def test_existing_rows_untouched_by_seeding(onboarded_db):
    conn = onboarded_db
    before = {t: [tuple(r) for r in conn.execute(q)] for t, q in {
        "pillar": "SELECT * FROM pillars WHERE name='Python Fundamentals'",
        "concept": "SELECT * FROM curriculum WHERE pillar='Python Fundamentals'",
        "rating": "SELECT * FROM ratings WHERE pillar_id=(SELECT id FROM pillars WHERE name='Python Fundamentals')",
    }.items()}
    seed_curriculum.ensure_curriculum_seeded(conn)
    conn.commit()
    for t, q in {
        "pillar": "SELECT * FROM pillars WHERE name='Python Fundamentals'",
        "concept": "SELECT * FROM curriculum WHERE pillar='Python Fundamentals'",
        "rating": "SELECT * FROM ratings WHERE pillar_id=(SELECT id FROM pillars WHERE name='Python Fundamentals')",
    }.items():
        assert [tuple(r) for r in conn.execute(q)] == before[t]
    # New pillars rank after everything already there, so no existing order shifts.
    top_old = conn.execute("SELECT MAX(seq) FROM pillars WHERE name NOT LIKE 'Foundations %'").fetchone()[0]
    low_new = conn.execute("SELECT MIN(seq) FROM pillars WHERE name LIKE 'Foundations %'").fetchone()[0]
    assert low_new > top_old


def test_old_entries_unchanged():
    old, new = _old_seed(), _seed()
    assert new["pillars"][:len(old["pillars"])] == old["pillars"]
    assert new["concepts"][:len(old["concepts"])] == old["concepts"]
    assert new["ratings"][:len(old["ratings"])] == old["ratings"]
    assert new["baseline_rating"] == old["baseline_rating"]
    # Everything added lives in new Foundations pillars only.
    assert all(c["pillar"].startswith(PREFIX) for c in new["concepts"][len(old["concepts"]):])
    assert all(_pillar_name(p).startswith(PREFIX) for p in new["pillars"][len(old["pillars"]):])
    assert all(r["pillar"].startswith(PREFIX) for r in new["ratings"][len(old["ratings"]):])


def test_no_duplicate_concept_names_case_insensitive():
    names = [c["concept"].strip().lower() for c in _seed()["concepts"]]
    assert len(names) == len(set(names))


def test_every_prereq_and_bridge_resolves():
    seed = _seed()
    names = {c["concept"] for c in seed["concepts"]}
    for c in _new_concepts():
        for p in _prereqs(c["prereqs"]):
            assert p in names, f"{c['concept']!r}: unknown prereq {p!r}"
            assert p != c["concept"]
        for b in c.get("bridges", []):
            assert b["to"] in names, f"{c['concept']!r}: unknown bridge target {b['to']!r}"
            assert b["to"] != c["concept"]
            assert b.get("exercise") and b.get("breaks_at")
    pillars = {_pillar_name(p) for p in seed["pillars"]}
    assert {c["pillar"] for c in _new_concepts()} <= pillars


def test_prereq_tiers_never_point_forward():
    by_name = {c["concept"]: c for c in _new_concepts()}
    for c in by_name.values():
        for p in _prereqs(c["prereqs"]):
            if p in by_name:
                assert by_name[p]["tier"] <= c["tier"], (c["concept"], p)


def _pillar_graph(derived: bool):
    """pillar -> set of pillars it depends on: explicit prereq_pillars, plus (derived=True)
    the edges the forest map infers from cross-pillar concept prereqs."""
    seed = _seed()
    dep = {_pillar_name(p): set() for p in seed["pillars"]}
    dep.update({c["pillar"]: set() for c in seed["concepts"]})  # pillars the seed only names via concepts
    for p in _foundation_pillars():
        dep[p["name"]].update(p["prereq_pillars"])
    if derived:
        pillar_of = {c["concept"]: c["pillar"] for c in seed["concepts"]}
        for c in _new_concepts():
            for pr in _prereqs(c["prereqs"]):
                if pillar_of[pr] != c["pillar"]:
                    dep[c["pillar"]].add(pillar_of[pr])
    return dep


def _closure(dep, p):
    seen, todo = set(), [p]
    while todo:
        for q in dep[todo.pop()]:
            if q not in seen:
                seen.add(q)
                todo.append(q)
    return seen


@pytest.mark.parametrize("derived", [False, True])
def test_no_pillar_prerequisite_cycles(derived):
    dep = _pillar_graph(derived)
    for p in dep:
        assert p not in _closure(dep, p), f"cycle through {p}"
    for p in _foundation_pillars():
        assert set(p["prereq_pillars"]) <= set(dep)


def _p(letter):
    return next(p["name"] for p in _foundation_pillars() if p["name"].startswith(f"{PREFIX}{letter}:"))


@pytest.mark.parametrize("a,b", [
    ("K", "A"), ("K", "B"), ("K", "C"), ("K", "D"), ("K", "D+"), ("K", "E"), ("K", "F"), ("K", "G"),
    ("K", "H"), ("K", "I"), ("K", "J"), ("K", "L"),
    ("L", "A"), ("L", "B"), ("L", "C"), ("L", "D"), ("L", "E"), ("L", "H"), ("L", "J"),
    ("B", "A"), ("B", "C"), ("B", "D"), ("B", "E"),
    ("C", "D"), ("C", "B"), ("D", "C"), ("D", "B"), ("A", "B"),
    ("J", "D"), ("J", "D+"), ("J", "E"), ("J", "F"), ("J", "G"), ("J", "H"), ("J", "I"),
    ("D+", "E"), ("D+", "F"), ("E", "C"),
])
def test_independent_tracks_are_not_chained(a, b):
    for derived in (False, True):
        dep = _pillar_graph(derived)
        assert _p(b) not in _closure(dep, _p(a)), f"{a} must not depend on {b}"
        assert _p(a) not in _closure(dep, _p(b)), f"{b} must not depend on {a}"


def test_real_dependencies_are_present():
    dep = _pillar_graph(False)
    assert _p("A") in _closure(dep, _p("E")) and _p("D") in _closure(dep, _p("E"))
    assert _p("E") in _closure(dep, _p("F"))
    assert {_p("D"), _p("C")} <= _closure(dep, _p("D+"))
    assert _p("A") in _closure(dep, _p("C"))


def test_new_pillars_use_registered_subjects_and_axes():
    seed = _seed()
    subject_of = {p["name"]: p["subject"] for p in _foundation_pillars()}
    assert all(subjects.exists(s) for s in subject_of.values())
    for c in _new_concepts():
        assert c["subject"] == subject_of[c["pillar"]]
    rated = {}
    for r in seed["ratings"]:
        if r["pillar"] in subject_of:
            assert r["subject"] == subject_of[r["pillar"]]
            rated.setdefault(r["pillar"], set()).add(r["axis"])
    for name, s in subject_of.items():
        assert rated[name] == set(subjects.get(s).axes)


def test_tier_one_comes_first():
    tiers = [c["tier"] for c in _new_concepts()]
    assert tiers == sorted(tiers)


def test_bridges_table_and_helper(onboarded_db):
    conn = onboarded_db
    seed_curriculum.ensure_curriculum_seeded(conn)
    conn.commit()
    rows = seed_curriculum.bridges_for("Chain rule and implicit differentiation", conn)
    assert rows and rows[0]["to_concept"] == "Backpropagation as the chain rule on a computation graph"
    assert set(rows[0]) == {"concept", "to_concept", "kind", "exercise", "breaks_at"}
    assert seed_curriculum.bridges_for("no such concept", conn) == []
    names = {r[0] for r in conn.execute("SELECT concept FROM curriculum")}
    for r in conn.execute("SELECT concept, to_concept FROM concept_bridges"):
        assert r["concept"] in names and r["to_concept"] in names
    # Bridges are never prerequisites.
    assert all("|" not in b["to_concept"] for b in seed_curriculum.bridges_for("Chain rule and implicit differentiation", conn))


def test_first_eight_bridges_present():
    pairs = {(c["concept"], b["to"]) for c in _new_concepts() for b in c.get("bridges", [])}
    must = [  # research file numbers 4, 5, 9, 11, 13, 14, 17, 19
        ("Partial derivatives, the gradient, and directional derivatives",
         "Gradient descent: update rule, step size, and convergence on quadratics"),
        ("Chain rule and implicit differentiation",
         "Backpropagation as the chain rule on a computation graph"),
        ("Symmetric matrices, the spectral theorem, and positive definiteness",
         "Principal component analysis as variance maximisation"),
        ("Least squares as orthogonal projection onto the column space",
         "Ordinary least squares: estimator, standard errors, and residual diagnostics"),
        ("Law of large numbers", "Simulation and Monte Carlo in code: seeds, sampling, and reproducibility"),
        ("Central limit theorem", "Bootstrap and resampling methods"),
        ("Mathematical induction: weak, strong, and structural",
         "Recursion and loop invariants: arguing correctness"),
        ("Matrices as linear maps: composition and geometric transformations",
         "Adjacency matrices and counting walks with powers of A"),
    ]
    for m in must:
        assert m in pairs, m
