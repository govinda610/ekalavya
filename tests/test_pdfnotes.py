"""Notes on the learner's PDFs: kept per page in a markdown file, confined to their PDFs."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-pdfnotes-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import pdfnotes  # noqa: E402
from eklavya.workspace import workspace_dir  # noqa: E402


@pytest.fixture(autouse=True)
def pdfs():
    ws = workspace_dir()
    (ws / "uploads").mkdir(parents=True, exist_ok=True)
    (ws / "Book.pdf").write_bytes(b"%PDF-1.4 book")
    (ws / "uploads" / "paper.pdf").write_bytes(b"%PDF-1.4 paper")
    (ws / "notes.txt").write_text("not a pdf")
    yield
    for f in (ws / "notes").glob("*.md") if (ws / "notes").exists() else []:
        f.unlink()


def test_lists_top_level_and_uploaded_pdfs_only():
    paths = {d["path"] for d in pdfnotes.list_pdfs()}
    assert paths == {"Book.pdf", "uploads/paper.pdf"}


def test_notes_are_kept_in_page_order_in_a_readable_markdown_file():
    pdfnotes.add_note("Book.pdf", 7, "Why does this bound hold?")
    notes = pdfnotes.add_note("Book.pdf", 2, "Key definition\nsecond line")
    assert [n["page"] for n in notes] == [2, 7]
    assert notes[0]["text"] == "Key definition\nsecond line"
    md = (workspace_dir() / "notes" / "Book.md").read_text()
    assert md.startswith("# Notes: Book.pdf") and "## Page 2" in md and "## Page 7" in md
    assert next(d for d in pdfnotes.list_pdfs() if d["path"] == "Book.pdf")["notes"] == 2


def test_delete_removes_one_note():
    pdfnotes.add_note("uploads/paper.pdf", 1, "a")
    pdfnotes.add_note("uploads/paper.pdf", 1, "b")
    assert [n["text"] for n in pdfnotes.delete_note("uploads/paper.pdf", 0)] == ["b"]


def test_paths_outside_the_learners_pdfs_are_refused():
    for bad in ("../../etc/passwd", "notes.txt", "missing.pdf", "/etc/hosts"):
        assert pdfnotes.pdf_path(bad) is None
        with pytest.raises(ValueError):
            pdfnotes.add_note(bad, 1, "x")


def test_empty_note_or_bad_page_is_refused():
    with pytest.raises(ValueError):
        pdfnotes.add_note("Book.pdf", 1, "   ")
    with pytest.raises(ValueError):
        pdfnotes.add_note("Book.pdf", 0, "x")
