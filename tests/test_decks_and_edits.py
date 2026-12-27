"""Tutor-made decks feed the learner's reviews ("Missed it" schedules a review of the item's
curriculum concept, without piling up lapses); the tutor can propose small editor changes only in
teaching modes; its design skills ship read-only; and every HTML artifact gets the design kit."""

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-decks-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import scheduling, tools  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402

CONCEPT = "Dictionaries and hashing"


@pytest.fixture(autouse=True)
def fresh():
    from eklavya import config
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    init_db()
    conn = connect()
    conn.execute("INSERT INTO curriculum(concept, prereqs, pillar) VALUES(?, '', 'Python')", (CONCEPT,))
    conn.commit()
    conn.close()
    yield


def _card(ref):
    conn = connect()
    row = conn.execute("SELECT * FROM cards WHERE ref = ?", (ref,)).fetchone()
    conn.close()
    return row


def _age_card(ref, minutes):
    """Pretend the card was last reviewed `minutes` ago and is due now."""
    from fsrs import Card
    conn = connect()
    row = conn.execute("SELECT state_json FROM cards WHERE ref = ?", (ref,)).fetchone()
    card = Card.from_json(row["state_json"])
    past = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    card.last_review = past
    card.due = past
    conn.execute("UPDATE cards SET state_json = ?, due = ? WHERE ref = ?",
                 (card.to_json(), past.isoformat(timespec="seconds"), ref))
    conn.commit()
    conn.close()


# ---------- deck results -> reviews ----------

def test_missed_schedules_a_review_under_the_curriculum_concept():
    out = scheduling.deck_result("dictionaries  and_hashing", correct=False)  # label variant
    assert out["ok"] and out["ref"] == CONCEPT
    assert "Added to your reviews" in out["note"]
    assert _card(CONCEPT)["lapses"] == 1


def test_missing_twice_in_a_row_counts_once():
    scheduling.deck_result(CONCEPT, correct=False)
    again = scheduling.deck_result(CONCEPT, correct=False)
    assert again["note"] == ""
    assert _card(CONCEPT)["lapses"] == 1


def test_got_it_never_creates_a_card_and_only_counts_when_due():
    assert scheduling.deck_result(CONCEPT, correct=True)["note"] == ""
    assert _card(CONCEPT) is None
    scheduling.deck_result(CONCEPT, correct=False)
    _age_card(CONCEPT, 60)
    out = scheduling.deck_result(CONCEPT, correct=True)
    assert out["note"].startswith("Review done")
    assert _card(CONCEPT)["lapses"] == 1   # a pass doesn't add a lapse


def test_unknown_concept_schedules_nothing():
    out = scheduling.deck_result("Quantum chromodynamics", correct=False)
    assert not out["ok"] and out["ref"] is None
    assert "isn't linked" in out["note"]
    conn = connect()
    assert conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == 0
    conn.close()


def test_deck_result_endpoint():
    from starlette.testclient import TestClient

    from eklavya.webapp import create_app

    c = TestClient(create_app())
    r = c.post("/api/deck/result", json={"concept": CONCEPT, "correct": False, "prompt": "Why tuples?"})
    assert r.status_code == 200 and r.json()["ref"] == CONCEPT
    assert c.post("/api/deck/result", json={"concept": "", "correct": False}).json()["ok"] is False


# ---------- editor proposals ----------

def test_propose_edit_marks_a_small_change_for_the_browser():
    out = tools.propose_edit("print(rank_students)", "print(rank_students(students))", "Call the function to see its result.")
    assert out.startswith(tools.EDIT_MARK)
    payload = json.loads(out[len(tools.EDIT_MARK):].split("\n", 1)[0])
    assert payload == {"find": "print(rank_students)", "replace": "print(rank_students(students))",
                       "why": "Call the function to see its result."}


def test_propose_edit_refuses_big_or_unexplained_changes():
    big = "\n".join(f"x{i} = {i}" for i in range(9))
    assert tools.propose_edit("", big, "a lot").startswith("not proposed")
    assert tools.propose_edit("a", "b", "  ").startswith("not proposed")
    assert tools.propose_edit("", "", "nothing").startswith("not proposed")


def test_editor_proposals_only_in_teaching_modes():
    for mode in ("chat", "practice", "campaign", "onboard"):
        assert tools.propose_edit in tools.tools_for(mode), mode
    for mode in ("mock", "gauntlet", "blitz", "boss", "takehome", "aiinterview"):
        assert tools.propose_edit not in tools.tools_for(mode), mode


# ---------- skills and the kit ----------

def test_skills_ship_read_only():
    from eklavya import config
    from eklavya.workspace import SKILLS_DIR, SKILLS_ROUTE, build_backend

    config.set_current_home(Path(_TMP))
    names = sorted(p.name for p in SKILLS_DIR.iterdir() if (p / "SKILL.md").exists())
    assert names == ["add-track", "curate-resources", "daily-plan", "exercise-authoring", "explainer-visuals",
                     "interview-landscape",
                     "practice-decks", "project-practice", "resume-claims", "skill-demand", "visual-design"]
    b = build_backend()
    assert "name: visual-design" in str(b.read(SKILLS_ROUTE + "visual-design/SKILL.md"))
    assert b.write(SKILLS_ROUTE + "new.md", "x").error


def test_page_loads_the_kit_into_artifacts_and_highlights_code():
    from eklavya.webapp import _INDEX

    for needle in ("function withKit", "/static/ek-kit/kit.css", "/static/ek-kit/kit.js",
                   "function codeArtifactHtml", "'/api/deck/result'", "function addEditProposal",
                   'id="askpop"', "onDidChangeCursorSelection"):
        assert needle in _INDEX, needle
    kit = Path(__file__).resolve().parents[1] / "src" / "eklavya" / "static" / "ek-kit"
    js = (kit / "kit.js").read_text()
    assert "EK.result" in js and "postMessage" in js and "data-ek-rate" in js
    assert "prefers-reduced-motion" in (kit / "kit.css").read_text()


def test_every_skill_has_a_name_and_description_and_loads():
    from deepagents.middleware.skills import SkillsMiddleware

    from eklavya import config
    from eklavya.workspace import SKILLS_ROUTE, build_backend

    config.set_current_home(Path(_TMP))
    m = SkillsMiddleware(backend=build_backend(), sources=[SKILLS_ROUTE])
    meta = m.before_agent({"messages": []}, None, {})["skills_metadata"]
    assert len(meta) == 11
    assert all(x["description"] and len(x["description"]) < 1024 for x in meta)


def test_following_a_single_link_puts_it_in_the_path():
    from eklavya.db import connect as _c

    out = tools.follow_source("link", "https://example.com/post", "A good post: what it teaches")
    assert out.startswith("added")
    conn = _c()
    row = conn.execute("SELECT title, url FROM path_items WHERE url = 'https://example.com/post'").fetchone()
    conn.close()
    assert row["title"] == "A good post: what it teaches"
    assert "already" in tools.follow_source("link", "https://example.com/post", "A good post: what it teaches")
