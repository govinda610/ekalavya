"""Interview campaigns — the file-backed list behind the campaign launcher.

A campaign is one living markdown file the agent maintains at
``workspace/campaigns/<company>-<role>.md`` (see ``prompts.CAMPAIGN``). There are
deliberately NO campaign tables or CRUD tools — the agent owns the file with the floor
file tools. This module only READS that folder so the SPA can offer a "resume a campaign"
picker beside the "start a new one" form. The first line of each file is the canonical
header ``# <Role> @ <Company> — status: active | won | lost | withdrawn``; we parse
role/company/status from it, falling back to the filename when a file hasn't grown its
header yet. Per-user: ``config.paths()`` is contextvar-aware, so each learner sees only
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
    """Every campaign markdown file, most-recently-touched first. Each entry carries the
    `file` name (used to resume), the parsed `role`/`company`/`status`, and `updated`
    (ISO). Missing folder → empty list."""
    d = _dir()
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.glob("*.md")):
        try:
            with p.open("r", encoding="utf-8", errors="replace") as f:
                first = f.readline()
            mtime = p.stat().st_mtime
        except OSError:
            continue
        role, company, status = _parse_header(first)
        out.append({
            "file": p.name,
            "role": role or p.stem,
            "company": company,
            "status": status or "active",
            "updated": datetime.fromtimestamp(mtime, timezone.utc).isoformat(timespec="seconds"),
        })
    out.sort(key=lambda c: c["updated"], reverse=True)
    return out
