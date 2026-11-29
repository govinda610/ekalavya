"""Notes on the learner's PDFs, kept per page.

The PDFs are the ones already in the workspace (top level and `uploads/`). Notes for each PDF are
one markdown file under `workspace/notes/`, readable by the learner and by the tutor with its
normal file tools:

    # Notes: uploads/Foundations_Curriculum.pdf

    ## Page 3
    - [2026-11-29 19:40] Why is the variance of a sum not the sum of variances here?
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from .workspace import workspace_dir

MAX_NOTE_CHARS = 4000
_PAGE = re.compile(r"^## Page (\d+)\s*$")
_NOTE = re.compile(r"^- \[([^\]]*)\] ?(.*)$")


def list_pdfs() -> list[dict]:
    """PDFs at the top of the workspace and in uploads/, newest first, with their note counts."""
    ws = workspace_dir()
    found = [p for d in (ws, ws / "uploads") if d.is_dir() for p in d.glob("*.pdf") if p.is_file()]
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"path": p.relative_to(ws).as_posix(), "name": p.name, "size": p.stat().st_size,
             "notes": len(get_notes(p.relative_to(ws).as_posix()))} for p in found]


def pdf_path(rel: str) -> Path | None:
    """The PDF at `rel` inside the workspace, or None if it isn't one of the learner's PDFs."""
    ws = workspace_dir().resolve()
    p = (ws / (rel or "")).resolve()
    if p.suffix.lower() != ".pdf" or not p.is_file() or p.parent not in (ws, ws / "uploads"):
        return None
    return p


def _notes_file(rel: str) -> Path:
    d = workspace_dir() / "notes"
    d.mkdir(exist_ok=True)
    return d / (rel.replace("/", "__").removesuffix(".pdf") + ".md")


def get_notes(rel: str) -> list[dict]:
    """Every note on one PDF, in page order: [{"page", "at", "text"}]."""
    f = workspace_dir() / "notes" / (rel.replace("/", "__").removesuffix(".pdf") + ".md")
    if not f.exists():
        return []
    notes: list[dict] = []
    page = 0
    for line in f.read_text().splitlines():
        if m := _PAGE.match(line):
            page = int(m.group(1))
        elif (m := _NOTE.match(line)) and page:
            notes.append({"page": page, "at": m.group(1), "text": m.group(2)})
        elif line.startswith("  ") and notes:
            notes[-1]["text"] += "\n" + line[2:]
    return notes


def _write(rel: str, notes: list[dict]) -> None:
    lines = [f"# Notes: {rel}"]
    for page in sorted({n["page"] for n in notes}):
        lines += ["", f"## Page {page}"]
        for n in (n for n in notes if n["page"] == page):
            first, *rest = n["text"].split("\n")
            lines.append(f"- [{n['at']}] {first}")
            lines += ["  " + r for r in rest]
    _notes_file(rel).write_text("\n".join(lines) + "\n")


def add_note(rel: str, page: int, text: str) -> list[dict]:
    """Add a note to page `page` of the PDF at `rel`; returns all its notes."""
    if pdf_path(rel) is None:
        raise ValueError("no such PDF")
    text = (text or "").strip()[:MAX_NOTE_CHARS]
    if not text or page < 1:
        raise ValueError("a note needs text and a page number of 1 or more")
    notes = get_notes(rel)
    notes.append({"page": int(page), "at": datetime.now().strftime("%Y-%m-%d %H:%M"), "text": text})
    notes.sort(key=lambda n: n["page"])  # stable: keeps the order within a page
    _write(rel, notes)
    return get_notes(rel)


def delete_note(rel: str, index: int) -> list[dict]:
    """Remove the note at position `index` (as listed by get_notes); returns what is left."""
    if pdf_path(rel) is None:
        raise ValueError("no such PDF")
    notes = get_notes(rel)
    if not 0 <= index < len(notes):
        raise ValueError("no such note")
    del notes[index]
    _write(rel, notes)
    return notes
