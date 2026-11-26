"""Files the learner attaches in chat, saved into their workspace under `uploads/` so the tutor can
read them with its normal file tools. Untrusted input: a short list of allowed types, a size cap
per file and per account, safe file names, and nothing is ever executed. A PDF also gets its text
extracted next to it (`<name>.txt`), so the tutor can read it without running anything."""

from __future__ import annotations

import re
from pathlib import Path

from .workspace import workspace_dir

MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_TOTAL_BYTES = 300 * 1024 * 1024
ALLOWED = {".pdf", ".txt", ".md", ".csv", ".json", ".py", ".ipynb", ".tex",
           ".png", ".jpg", ".jpeg", ".webp", ".gif"}
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _uploads_dir() -> Path:
    d = workspace_dir() / "uploads"
    d.mkdir(exist_ok=True)
    return d


def safe_name(filename: str) -> str:
    """A plain file name: letters, digits, dot, dash, underscore; no path parts, no leading dot."""
    base = Path(filename or "").name
    stem, ext = Path(base).stem, Path(base).suffix.lower()
    stem = _UNSAFE.sub("-", stem).strip("-.") or "file"
    return stem[:80] + ext


def save_upload(filename: str, data: bytes) -> dict:
    """Store one attachment. Returns {"ok", "path", "text_path"?} or {"ok": False, "error"}."""
    name = safe_name(filename)
    ext = Path(name).suffix
    if ext not in ALLOWED:
        return {"ok": False, "error": f"{ext or 'that file type'} isn't supported. Allowed: "
                                      + ", ".join(sorted(ALLOWED))}
    if len(data) > MAX_FILE_BYTES:
        return {"ok": False, "error": "File too large (max 15 MB)."}
    d = _uploads_dir()
    used = sum(p.stat().st_size for p in d.iterdir() if p.is_file())
    if used + len(data) > MAX_TOTAL_BYTES:
        return {"ok": False, "error": "Your uploads folder is full (300 MB). Delete old files first."}
    target = d / name
    n = 2
    while target.exists():  # never overwrite an earlier upload
        target = d / f"{Path(name).stem}-{n}{ext}"
        n += 1
    target.write_bytes(data)
    out = {"ok": True, "path": f"/workspace/uploads/{target.name}"}
    if ext == ".pdf":
        from .resume import extract_pdf_text

        text = extract_pdf_text(data, max_chars=2_000_000)  # whole documents, not just a résumé
        if not text.startswith("error:"):
            target.with_name(target.name + ".txt").write_text(text)
            out["text_path"] = out["path"] + ".txt"
    return out
