"""Interview Campaign mode.

The campaign itself is a single living markdown file the agent maintains with the floor
file tools (read_file / write_file / edit_file), so there are deliberately NO campaign
tables or CRUD tools to test. The one additive capability is `schedule_review`: turning a
weakness surfaced in a retro (with no graded drill) into both a misconceptions-ledger row
AND a scheduled FSRS card, so it resurfaces in daily practice. These tests cover that tool
and the uniform mode wiring (mirroring test_gauntlet_mode).
"""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-campaign-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import prompts, tools, webapp  # noqa: E402
from eklavya.db import connect, init_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    from eklavya import config as _cfg
    db = _cfg.DB_PATH
    if db.exists():
        db.unlink()
    init_db()
    yield


# --- the one additive capability: schedule_review -------------------------

def test_schedule_review_logs_ledger_and_schedules_card():
    """Both halves of the loop: a misconceptions-ledger row AND an FSRS card with a due date."""
    out = tools.schedule_review("Cypher query planning", note="fumbled in Outreach round 1")
    assert "Cypher query planning" in out

    conn = connect()
    try:
        ledger = conn.execute("SELECT concept, wrong_model FROM misconceptions").fetchall()
        cards = conn.execute("SELECT ref, due FROM cards WHERE ref = ?",
                             ("Cypher query planning",)).fetchall()
    finally:
        conn.close()

    assert len(ledger) == 1
    assert ledger[0]["concept"] == "Cypher query planning"
    assert ledger[0]["wrong_model"] == "fumbled in Outreach round 1"
    assert len(cards) == 1 and cards[0]["due"]   # a review card now exists, with a due date


def test_schedule_review_ignores_empty_concept():
    out = tools.schedule_review("   ")
    assert "ignored" in out
    conn = connect()
    try:
        n = conn.execute("SELECT COUNT(*) AS c FROM misconceptions").fetchone()["c"]
    finally:
        conn.close()
    assert n == 0


def test_schedule_review_is_a_shared_agent_tool():
    """It's general — available in every mode, not bound to the campaign."""
    assert tools.schedule_review in tools.AGENT_TOOLS


# --- uniform mode wiring (mirrors test_gauntlet_mode) ---------------------

def test_campaign_registered_in_every_mode_map():
    assert webapp._PROMPTS["campaign"] is prompts.CAMPAIGN
    assert "campaign" in webapp._KICKOFF
    assert "campaign" in webapp._MODE_LABEL
    assert "campaign" in webapp._SESSION_MODES          # opens a session + gets the clock
    assert webapp._SESSION_MIN["campaign"] == 60
    assert 'value="campaign"' in webapp._INDEX          # selectable in the SPA


def test_campaign_prompt_drives_a_markdown_doc_and_feeds_forward():
    g = prompts.CAMPAIGN
    assert "INTERVIEW CAMPAIGN" in g
    assert "/workspace/campaigns/" in g                 # the single source of truth (a file)
    assert "schedule_review" in g                       # the weakness → FSRS feed-forward
    assert "write_file" in g and "edit_file" in g       # maintained with the floor file tools


def test_campaign_prompt_covers_all_round_types_and_the_per_round_loop():
    """Slice 2: the round types the mock mode doesn't rehearse are covered, and prep runs
    as an explicit per-round loop rather than a single global pass."""
    g = prompts.CAMPAIGN
    assert "ROUND PLAYBOOKS" in g
    for rtype in ("recruiter", "hiring_manager", "bar_raiser", "panel"):
        assert rtype in g                                   # the rounds mock mode skips
    assert "prep → rehearse → retro → feed-forward" in g    # the per-round lifecycle loop


def test_campaign_prompt_has_logged_in_recon_handoff():
    """Slice 4: gated intel (full JD, recruiter thread, Glassdoor) is reached by the learner's
    own logged-in session, saved into the workspace, and read back — never by bypassing a login."""
    g = prompts.CAMPAIGN
    assert "behind a login" in g                       # names the gated-content gap
    assert "never try to bypass any login or\n   captcha" in g or "bypass any login or" in g
    assert "while they're logged in" in g              # the human-save/paste handoff
    assert "read_file" in g                            # read back with the existing floor tool


def test_campaign_prompt_offers_recon_tools_when_connected():
    """Slice 4b: when a local Gmail/Calendar/Indeed MCP is wired in, the campaign agent uses
    it for the same gated intel; absent, it falls back to the save-and-paste handoff."""
    g = prompts.CAMPAIGN
    assert "recon MCP tools are connected" in g
    assert "Gmail, Calendar or Indeed" in g
    assert "the save-and-paste handoff" in g           # the no-tool fallback stays the path


def test_recon_mcp_servers_load_only_locally(tmp_path, monkeypatch):
    """Slice 4b: recon MCP servers (learner OAuth creds in-process) load only when local,
    from a gitignored JSON file; deployed or missing-file means none, while the core
    Context7 docs server stays present regardless."""
    from eklavya import config as _cfg
    from eklavya import mcp_client

    cfg = tmp_path / "mcp_recon.json"
    cfg.write_text('{"gmail": {"transport": "stdio", "command": "true"}}')
    monkeypatch.setenv("EKLAVYA_MCP_RECON", str(cfg))

    monkeypatch.setattr(_cfg, "DEPLOYED", True)
    assert "gmail" not in mcp_client._servers()        # never in a hosted deploy
    assert "context7" in mcp_client._servers()

    monkeypatch.setattr(_cfg, "DEPLOYED", False)
    assert "gmail" in mcp_client._servers()            # local: recon server loads
    assert "context7" in mcp_client._servers()

    monkeypatch.setenv("EKLAVYA_MCP_RECON", str(tmp_path / "absent.json"))
    assert "gmail" not in mcp_client._servers()        # no file -> graceful fallback
    assert "context7" in mcp_client._servers()


def test_config_route_exposes_campaign_kickoff():
    from starlette.testclient import TestClient
    cfg = TestClient(webapp.create_app()).get("/api/config").json()
    assert "campaign" in cfg["kickoff"]
