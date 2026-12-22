"""Interview campaigns — the file-backed list behind the campaign launcher.

A campaign is one living markdown file the agent maintains at
``workspace/campaigns/<company>-<role>.md`` (see ``prompts.CAMPAIGN``). There are
deliberately NO campaign tables or CRUD tools — the agent owns the file with the floor
file tools. This module only READS that folder so the SPA can offer a "resume a campaign"
picker beside the "start a new one" form. The first line of each file is the canonical
header ``# <Role> @ <Company> — status: active | won | lost | withdrawn``; we parse
role/company/status from it, falling back to the filename when a file hasn't grown its
header yet. A finished campaign is never deleted: its file (with an "Outcome & lessons"
section) and folder move to ``campaigns/archive/``, listed here as ``archived`` so the
learner and the agent can reuse its prep and learn from it. Per-user: ``config.paths()`` is contextvar-aware, so each learner sees only
their own campaigns.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from . import config

# `# <Role> @ <Company> — status: <status>` — em dash or hyphen before status; status optional.
_HEADER = re.compile(
    r"^#\s*(?P<role>.+?)\s+@\s+(?P<company>.+?)"
    r"(?:\s*[—–-]\s*status:\s*(?P<status>[A-Za-z]+))?\s*$"
)
_STATUSES = ("active", "won", "lost", "withdrawn")


def _dir():
    return config.paths().workspace / "campaigns"


def _parse_header(first_line: str) -> tuple[str | None, str | None, str | None]:
    m = _HEADER.match(first_line.strip())
    if not m:
        return None, None, None
    status = (m.group("status") or "").strip().lower()
    return (m.group("role").strip(), m.group("company").strip(),
            status if status in _STATUSES else None)


def list_campaigns() -> list[dict]:
    """Every campaign markdown file, living ones first, then archived ones; each group
    most-recently-touched first. Each entry carries the `file` path relative to the
    campaigns folder (used to resume: ``archive/<name>.md`` for an archived one), the parsed
    `role`/`company`/`status`, `archived`, and `updated` (ISO). Missing folder → empty list."""
    d = _dir()
    if not d.is_dir():
        return []
    out = []
    for folder, archived in ((d, False), (d / "archive", True)):
        for p in sorted(folder.glob("*.md")) if folder.is_dir() else []:
            try:
                with p.open("r", encoding="utf-8", errors="replace") as f:
                    first = f.readline()
                mtime = p.stat().st_mtime
            except OSError:
                continue
            role, company, status = _parse_header(first)
            out.append({
                "file": f"archive/{p.name}" if archived else p.name,
                "role": role or p.stem,
                "company": company,
                "status": status or ("withdrawn" if archived else "active"),
                "archived": archived,
                "updated": datetime.fromtimestamp(mtime, timezone.utc).isoformat(timespec="seconds"),
            })
    out.sort(key=lambda c: c["updated"], reverse=True)
    out.sort(key=lambda c: c["archived"])        # stable: living first, each group newest first
    return out
