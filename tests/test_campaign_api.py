"""The file-backed campaign list behind the launcher's "resume a campaign" picker.

A campaign is a living markdown file the agent maintains in workspace/campaigns/ (no DB,
no CRUD tool). `campaigns.list_campaigns()` just reads that folder and parses each file's
header line; `/api/campaigns` exposes it to the SPA. These tests cover the parsing, the
filename fallback, and the empty case.
"""

import os
import shutil
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-campaign-api-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import campaigns, config, webapp  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_campaigns_dir():
    """A clean workspace/campaigns/ per test (removing any files from the previous one)."""
    d = config.paths().workspace / "campaigns"
    if d.exists():
        shutil.rmtree(d)
    yield d


def _write(d: Path, name: str, text: str):
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text, encoding="utf-8")


def test_no_folder_is_empty(fresh_campaigns_dir):
    # remove the folder entirely — a learner who's never run a campaign
    d = fresh_campaigns_dir
    if d.exists():
        d.rmdir()
    assert campaigns.list_campaigns() == []


def test_parses_header_into_role_company_status(fresh_campaigns_dir):
    _write(fresh_campaigns_dir, "outreach-senior-ai-engineer.md",
           "# Senior AI Engineer @ Outreach — status: active\n\n## Intake\n...")
    rows = campaigns.list_campaigns()
    assert len(rows) == 1
    c = rows[0]
    assert c["file"] == "outreach-senior-ai-engineer.md"
    assert c["role"] == "Senior AI Engineer"
    assert c["company"] == "Outreach"
    assert c["status"] == "active"
    assert c["updated"]


def test_status_variants_and_hyphen_separator(fresh_campaigns_dir):
    _write(fresh_campaigns_dir, "acme-mle.md", "# MLE @ Acme - status: won\n")
    _write(fresh_campaigns_dir, "beta-ds.md", "# Data Scientist @ Beta — status: WITHDRAWN\n")
    by_file = {c["file"]: c for c in campaigns.list_campaigns()}
    assert by_file["acme-mle.md"]["status"] == "won"
    assert by_file["beta-ds.md"]["status"] == "withdrawn"  # normalised to lowercase


def test_headerless_file_falls_back_to_filename(fresh_campaigns_dir):
    _write(fresh_campaigns_dir, "draft-notes.md", "just some notes, no header yet\n")
    c = campaigns.list_campaigns()[0]
    assert c["role"] == "draft-notes"   # the stem
    assert c["company"] is None
    assert c["status"] == "active"      # default


def test_api_campaigns_lists_entries(fresh_campaigns_dir):
    from starlette.testclient import TestClient

    _write(fresh_campaigns_dir, "outreach-senior-ai-engineer.md",
           "# Senior AI Engineer @ Outreach — status: active\n")
    body = TestClient(webapp.create_app()).get("/api/campaigns").json()
    assert isinstance(body, list) and len(body) == 1
    assert body[0]["company"] == "Outreach" and body[0]["status"] == "active"


def test_archived_campaigns_are_listed_after_living_ones(fresh_campaigns_dir):
    # a finished campaign moves to campaigns/archive/ with its lessons, never deleted
    _write(fresh_campaigns_dir / "archive", "outreach-kg.md",
           "# Applied Scientist @ Outreach — status: withdrawn\n\n## Outcome & lessons\n- role closed\n")
    _write(fresh_campaigns_dir, "acme-mle.md", "# MLE @ Acme — status: active\n")
    rows = campaigns.list_campaigns()
    assert [r["file"] for r in rows] == ["acme-mle.md", "archive/outreach-kg.md"]
    assert [r["archived"] for r in rows] == [False, True]
    assert rows[1]["status"] == "withdrawn" and rows[1]["company"] == "Outreach"
