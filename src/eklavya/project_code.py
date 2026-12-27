"""The code of a learner's own project, copied once so the tutor can read it and build practice from it.

It comes from a folder they choose in the browser, a public GitHub link, or (on their own computer) a
folder path. The copy lives in the learner's workspace under projects/<name>/. Only text files of a
normal size are kept: keys, hidden files, installed libraries and build output are left out. The
original is never changed, and a lab gets its own copy of the copy.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path

from . import config
from .exercises import ExerciseError
from .workspace import _is_forbidden, workspace_dir

MAX_FILES = 1000
MAX_BYTES = 10_000_000
MAX_FILE_BYTES = 200_000
MAX_PROJECTS = 40

_SKIP_FOLDERS = {"node_modules", "venv", "env", "__pycache__", "site-packages", "dist", "build", "target",
                 "vendor", "coverage", "htmlcov"}
_KEEP = {".py", ".pyi", ".ipynb", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".html", ".css", ".vue", ".svelte", ".java",
         ".kt", ".go", ".rs", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".rb", ".php", ".swift", ".scala", ".r", ".jl",
         ".sh", ".sql", ".md", ".rst", ".txt", ".toml", ".yaml", ".yml", ".json", ".ini", ".cfg"}
_KEEP_NAMES = {"dockerfile", "makefile", "procfile"}
_SECRET = re.compile(r"credential|secret|password|service.?account|token\.(json|txt)|^id_(rsa|ed25519|ecdsa)", re.IGNORECASE)


def wanted(rel: str, size: int) -> bool:
    """Whether this file belongs in the copy, by its path and size."""
    parts = rel.split("/")
    name = parts[-1]
    if any(p in ("", "..") or p.startswith(".") for p in parts) or any(p.lower() in _SKIP_FOLDERS for p in parts[:-1]):
        return False
    # secrets.py is code people write; secrets.yaml is where keys are kept
    if _SECRET.search(name) and Path(name).suffix.lower() not in (".py", ".js", ".ts", ".go", ".java", ".rs"):
        return False
    return size <= MAX_FILE_BYTES and (Path(name).suffix.lower() in _KEEP or name.lower() in _KEEP_NAMES)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "project"


def folder(name: str) -> Path:
    return workspace_dir() / "projects" / slug(name)


def files(name: str) -> list[str]:
    """The files of the copy, as paths inside the project; [] when there is no copy."""
    root = folder(name)
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()) if root.is_dir() else []


def _save(name: str, items) -> list[str]:
    """Replace the copy with `items`, (path, size, read) triples. The old copy stays if anything fails."""
    root = folder(name)
    root.parent.mkdir(parents=True, exist_ok=True)
    if not root.is_dir() and sum(p.is_dir() for p in root.parent.iterdir()) >= MAX_PROJECTS:
        raise ExerciseError(f"you already have the code of {MAX_PROJECTS} projects here; remove one first.")
    count = total = 0
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".new-") as tmp:
        new = Path(tmp) / "code"
        for rel, size, read in items:
            if not wanted(rel, size):
                continue
            count, total = count + 1, total + size
            if count > MAX_FILES or total > MAX_BYTES:
                raise ExerciseError(f"that is more than {MAX_FILES} code files or {MAX_BYTES // 1_000_000} MB. "
                                    "Choose a smaller folder, such as the one with the main code.")
            dest = new.joinpath(*rel.split("/"))
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(read())
        if not count:
            raise ExerciseError("no code files were found there.")
        if root.is_dir():
            shutil.rmtree(root)
        new.rename(root)
    return files(name)


def save_files(name: str, items: list[tuple[str, bytes]]) -> list[str]:
    """Files sent by the browser's folder picker. Their paths start with the chosen folder's own name."""
    return _save(name, ((rel.partition("/")[2] or rel, len(data), lambda data=data: data) for rel, data in items))


def bring_in(name: str, source: str) -> list[str]:
    """Copy the code from a public GitHub link or, on the learner's own computer, a folder path."""
    source = source.strip()
    if "github.com/" in source:
        return _from_github(name, source)
    if config.DEPLOYED:
        raise ExerciseError("this site cannot see folders on your computer. Choose the folder with the button in "
                            "Your Path, or give a public GitHub link.")
    root = Path(source).expanduser().resolve()
    if not root.is_dir():
        raise ExerciseError(f"there is no folder {source}.")
    if root in (Path.home().resolve(), Path(root.anchor)) or _is_forbidden(str(root)):
        raise ExerciseError("choose the project's own folder.")
    return _save(name, _walk(root))


def _walk(root: Path):
    """(path, size, read) for each file under `root`; never enters skipped folders or follows links."""
    for at, dirs, names in os.walk(root):
        here = Path(at)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in _SKIP_FOLDERS
                         and not (here / d).is_symlink())
        for n in sorted(names):
            p = here / n
            if p.is_file() and not p.is_symlink():
                yield p.relative_to(root).as_posix(), p.stat().st_size, p.read_bytes


def _from_github(name: str, link: str) -> list[str]:
    from . import lab_downloads
    from .github import _parse

    kind, parts = _parse(link)
    if kind != "repo":
        raise ExerciseError("give the link of one repository, such as https://github.com/owner/name.")
    archive = lab_downloads.repo_archive("/".join(parts[:2]), "HEAD")
    return _save(name, lab_downloads.archive_files(archive))


def read(name: str, path: str = "", find: str = "", start: int = 1) -> str:
    """The file list, a file, or every line with `find`, for a tutor in another app that has no file tools."""
    from . import oss

    path, everything = path.strip().strip("/"), files(name)
    if path in everything:
        return oss.show(path, path, (folder(name) / path).read_text(encoding="utf-8", errors="replace"), find, start,
                        "The learner's own project.")
    inside = [f for f in everything if not path or f.startswith(path + "/")]
    if not find.strip():
        return "\n".join(inside) or f"There is no {path} in {name}."
    found = [f"{f}:{n}: {line.strip()[:200]}" for f in inside
             for n, line in enumerate((folder(name) / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1)
             if find.strip().casefold() in line.casefold()]
    return "\n".join(found[:100]) or f"Nothing in {name} contains: {find}"


def remove(name: str) -> None:
    shutil.rmtree(folder(name), ignore_errors=True)
