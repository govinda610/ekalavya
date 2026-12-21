"""What only the learner's own computer can see: their paper folders and their projects.

`eklavya sync-local` runs on the learner's machine (never on the server). It reads paper PDFs in
the folders they follow (title, plus the first page as the card's content) and, optionally,
activity from the cross-agent project scan, and puts both into their Path. With --dry-run it
only says what it would add, so the learner can look before anything is stored.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

FIRST_PAGE_CHARS = 3000


_JUNK_TITLES = ("microsoft word", "untitled", "arxiv", "template", "powerpoint", "slide", "document")


def _title(pdf: Path, meta_title: str | None) -> str:
    """The paper's title: its metadata title when that looks real, else its file name."""
    t = " ".join((meta_title or "").split())
    low = t.lower()
    if len(t) < 8 or any(j in low for j in _JUNK_TITLES) or low.endswith((".doc", ".docx", ".tex", ".dvi", ".pdf")) \
            or ("_" in t and " " not in t):
        t = pdf.stem.replace("__", ": ").replace("_", " ").strip()
    return t[:300]


def read_pdf(pdf: Path) -> dict | None:
    """One paper as a Path item, or None if it can't be read."""
    import logging

    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)   # malformed-but-readable PDFs are common

    try:
        reader = PdfReader(str(pdf))
        meta = reader.metadata or {}
        text = (reader.pages[0].extract_text() or "") if reader.pages else ""
    except Exception:  # noqa: BLE001 — a broken or encrypted PDF is skipped
        return None
    st = pdf.stat()
    key = hashlib.sha1(f"{pdf.name}|{st.st_size}".encode()).hexdigest()[:16]   # survives moving the file
    return {"kind": "paper", "external_id": f"local:{key}", "title": _title(pdf, meta.get("/Title")),
            "url": pdf.as_uri(), "author": str(meta.get("/Author") or "")[:120],
            "body": " ".join(text.split())[:FIRST_PAGE_CHARS]}


def scan_folder(folder: Path, limit: int | None = None) -> list[dict]:
    """Every readable PDF under `folder` (newest first)."""
    pdfs = sorted(folder.expanduser().rglob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for pdf in pdfs[:limit] if limit else pdfs:
        item = read_pdf(pdf)
        if item:
            out.append(item)
    return out


def sync_folders(dry_run: bool = False, limit: int | None = None) -> list[tuple[str, int, int]]:
    """Read every followed local folder. Returns (folder, PDFs read, new items) per folder."""
    from .path import add_items, list_sources

    report = []
    for src in list_sources():
        if src["kind"] != "local_folder":
            continue
        folder = Path(src["ref"]).expanduser()
        if not folder.is_dir():
            report.append((src["ref"], 0, 0))
            continue
        items = scan_folder(folder, limit=limit)
        new = 0 if dry_run else add_items(src["id"], items)
        report.append((src["ref"], len(items), new))
    return report
