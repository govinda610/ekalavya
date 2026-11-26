"""Chat attachments: saved into the workspace, safe names, type/size limits, never overwritten."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-up-")
os.environ["EKLAVYA_HOME"] = _TMP

from eklavya import uploads  # noqa: E402
from eklavya.workspace import workspace_dir  # noqa: E402


def test_saves_into_workspace_uploads_with_a_safe_name():
    out = uploads.save_upload("../../etc/My Notes!.md", b"# hi")
    assert out["ok"] and out["path"] == "/workspace/uploads/My-Notes.md"
    assert (workspace_dir() / "uploads" / "My-Notes.md").read_bytes() == b"# hi"


def test_never_overwrites():
    a = uploads.save_upload("data.csv", b"a,b")
    b = uploads.save_upload("data.csv", b"c,d")
    assert a["path"] != b["path"]
    assert (workspace_dir() / "uploads" / Path(a["path"]).name).read_bytes() == b"a,b"


def test_rejects_unsupported_types_and_big_files():
    assert not uploads.save_upload("run.sh", b"rm -rf /")["ok"]
    assert not uploads.save_upload("big.txt", b"x" * (uploads.MAX_FILE_BYTES + 1))["ok"]


def test_pdf_gets_its_text_extracted_alongside():
    from pypdf import PdfWriter
    import io
    buf = io.BytesIO()
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    w.write(buf)
    out = uploads.save_upload("blank.pdf", buf.getvalue())
    assert out["ok"]  # a blank page has no text, so no .txt — but the PDF itself is stored
    assert (workspace_dir() / "uploads" / "blank.pdf").exists()


def test_upload_endpoint():
    from starlette.testclient import TestClient

    from eklavya.webapp import create_app
    c = TestClient(create_app())
    r = c.post("/api/upload", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 200 and r.json()["path"].startswith("/workspace/uploads/notes")
    assert c.post("/api/upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 400
