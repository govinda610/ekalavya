"""Multi-file exercises ("labs"): a folder of code and tests the learner edits and runs.

A shipped lab lives in the package at `exercises/<slug>/`, with `.hidden/` holding the reference
solution and the hidden tests. Starting a lab copies it, WITHOUT `.hidden/`, into the learner's
own workspace at `exercises/<slug>/` (the workspace is per account, and confined to the
account's folder when deployed). Every file access goes through `exercise_path`, the one place
that confines a path to one exercise folder.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
from pathlib import Path

from . import config
from .workspace import workspace_dir

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")
LABS_DIR = Path(__file__).parent / "exercises"
KINDS = ("dsa", "debug", "implementation", "takehome")
READONLY = ("README.md", "exercise.json")  # the brief and the manifest are not the learner's to edit
WRITABLE_EXT = (".py", ".md", ".txt", ".json", ".jsonl", ".csv", ".toml", ".ini", ".cfg", ".yaml", ".yml", ".sql")
MAX_FILE_BYTES = 200_000
MAX_FILES = 150
MAX_TOTAL_BYTES = 3_000_000
MAX_EXERCISES = 20
MAX_PATH = 240


class ExerciseError(Exception):
    """A refusal with the HTTP status the web layer should answer with."""

    def __init__(self, message: str, status: int = 400, **extra):
        super().__init__(message)
        self.status = status
        self.extra = extra


def _skipped(name: str) -> bool:
    """Names never shown or reachable: hidden files and folders (.hidden, .ek, .git ...)
    and Python's caches."""
    return (name.startswith(".") and name != ".gitignore") or name == "__pycache__"


def exercise_dir(slug: str) -> Path:
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        raise ExerciseError("That is not a valid exercise name.")
    return workspace_dir() / "exercises" / slug


def exercise_path(slug: str, rel: str) -> Path:
    """The absolute path of `rel` inside exercise `slug`, or ExerciseError. Refuses absolute
    paths, `..`, backslashes, NUL, hidden or cache segments, names starting with '-', and any
    symlink on the way, then checks the resolved path is still inside the exercise folder."""
    root = exercise_dir(slug)
    if (not isinstance(rel, str) or not rel or len(rel) > MAX_PATH or "\x00" in rel
            or "\\" in rel or rel.startswith("/")):
        raise ExerciseError("That file path is not allowed.")
    parts = rel.split("/")
    for part in parts:
        if part in ("", ".", "..") or len(part) > 100 or part.startswith("-") or _skipped(part):
            raise ExerciseError("That file path is not allowed.")
    p = root.parent
    for part in [root.name, *parts]:
        if p.is_symlink():
            raise ExerciseError("That file path is not allowed.")
        p = p / part
    if p.is_symlink():
        raise ExerciseError("That file path is not allowed.")
    target = (root / rel).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ExerciseError("That file path is not allowed.")
    return target


def validate_manifest(m: dict, folder: Path) -> dict:
    """Check an exercise.json against the folder it sits in; returns it with defaults filled."""
    if not isinstance(m, dict):
        raise ExerciseError("exercise.json must be a JSON object.")
    errors = []
    for key, kind in (("slug", str), ("title", str), ("kind", str), ("entry", str),
                      ("open_files", list), ("protected", list), ("concepts", list)):
        if not isinstance(m.get(key), kind):
            errors.append(f"'{key}' is missing or is not a {kind.__name__}")
    if m.get("slug") != folder.name:
        errors.append(f"'slug' must match the folder name '{folder.name}'")
    if m.get("kind") not in KINDS:
        errors.append(f"'kind' must be one of {', '.join(KINDS)}")
    difficulty = m.get("difficulty", 3)
    if not isinstance(difficulty, int) or not 1 <= difficulty <= 5:
        errors.append("'difficulty' must be a whole number from 1 to 5")
    timeout = m.get("test_timeout_s", 10)
    if not isinstance(timeout, (int, float)) or not 1 <= timeout <= 20:
        errors.append("'test_timeout_s' must be a number from 1 to 20")
    for rel in ([m["entry"]] if isinstance(m.get("entry"), str) else []) + [
            f for f in m.get("open_files") or [] if isinstance(f, str)]:
        if not (folder / rel).is_file():
            errors.append(f"'{rel}' is listed but does not exist")
    if errors:
        raise ExerciseError("This exercise is not set up correctly: " + "; ".join(errors) + ".")
    return {**m, "difficulty": difficulty, "test_timeout_s": timeout}


def load_manifest(folder: Path) -> dict:
    try:
        m = json.loads((folder / "exercise.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ExerciseError("There is no such exercise.", 404) from None
    except ValueError:
        raise ExerciseError("exercise.json is not valid JSON.") from None
    return validate_manifest(m, folder)


def manifest(slug: str) -> dict:
    return load_manifest(exercise_dir(slug))


def _is_protected(rel: str, m: dict) -> bool:
    """`protected` entries ending in '/' are folders; others match a path or a file name."""
    return any(rel.startswith(p) if p.endswith("/") else rel == p or rel.rsplit("/", 1)[-1] == p
               for p in m["protected"])


def tree(slug: str) -> list[dict]:
    """Every visible file of the exercise: path, size, mtime_ns, protected, readonly."""
    root = exercise_dir(slug)
    m = manifest(slug)
    files = []
    for dirpath, dirnames, filenames in os.walk(root):  # does not follow symlinked folders
        dirnames[:] = sorted(d for d in dirnames if not _skipped(d))
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if _skipped(name) or p.is_symlink():
                continue
            rel = p.relative_to(root).as_posix()
            st = p.stat()
            files.append({"path": rel, "size": st.st_size, "mtime_ns": str(st.st_mtime_ns),
                          "protected": _is_protected(rel, m), "readonly": rel in READONLY})
    return files


def read_file(slug: str, rel: str) -> dict:
    p = exercise_path(slug, rel)
    if not p.is_file():
        raise ExerciseError("There is no such file.", 404)
    st = p.stat()
    if st.st_size > MAX_FILE_BYTES:
        raise ExerciseError("This file is too big to open here.", 413)
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise ExerciseError("This file is not text, so it cannot be opened here.", 415) from None
    return {"path": rel, "text": text, "mtime_ns": str(st.st_mtime_ns), "readonly": rel in READONLY}


def write_file(slug: str, rel: str, text: str, if_match: str | None = None) -> dict:
    """Save `text` to `rel`, creating it if needed. `if_match` is the mtime_ns the client last
    saw (a string: nanoseconds do not fit in a JavaScript number): if the file changed on disk since (the tutor or another tab wrote it), refuse with 409
    and the current mtime_ns, so the client can offer reload or keep-mine."""
    p = exercise_path(slug, rel)
    if not exercise_dir(slug).is_dir():
        raise ExerciseError("There is no such exercise.", 404)
    if rel in READONLY or p.is_dir():
        raise ExerciseError("This file is read-only.", 403)
    if p.suffix.lower() not in WRITABLE_EXT:
        raise ExerciseError("Only text files (.py, .md, .json, .csv, .txt and similar) can be saved.", 415)
    if not isinstance(text, str):
        raise ExerciseError("The file content must be text.")
    data = text.encode("utf-8")
    if len(data) > MAX_FILE_BYTES:
        raise ExerciseError("This file is too big (the limit is 200 KB).", 413)
    files = tree(slug)
    old = next((f for f in files if f["path"] == rel), None)
    if old and if_match is not None and old["mtime_ns"] != if_match:
        raise ExerciseError("This file changed on disk.", 409, mtime_ns=old["mtime_ns"])
    if old is None and len(files) >= MAX_FILES:
        raise ExerciseError(f"An exercise can have at most {MAX_FILES} files.", 413)
    if sum(f["size"] for f in files) - (old["size"] if old else 0) + len(data) > MAX_TOTAL_BYTES:
        raise ExerciseError("This exercise is too big (the limit is 3 MB).", 413)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return {"path": rel, "mtime_ns": str(p.stat().st_mtime_ns)}


def _summary(folder: Path) -> str:
    """The README's first paragraph, for the lab list."""
    try:
        paras = (folder / "README.md").read_text(encoding="utf-8").split("\n\n")
    except OSError:
        return ""
    return next((" ".join(p.split()) for p in paras if p.strip() and not p.lstrip().startswith("#")), "")


def list_labs() -> list[dict]:
    """The labs shipped with the app, and whether this learner has started each."""
    labs = []
    for folder in sorted(LABS_DIR.iterdir()):
        if not (folder / "exercise.json").is_file():
            continue
        m = load_manifest(folder)
        labs.append({"slug": m["slug"], "title": m["title"], "kind": m["kind"],
                     "difficulty": m["difficulty"], "time_limit_min": m.get("time_limit_min"),
                     "concepts": m["concepts"], "summary": _summary(folder),
                     "started": exercise_dir(m["slug"]).is_dir()})
    return labs


def start_lab(slug: str) -> dict:
    """Copy a shipped lab into the learner's workspace (never its .hidden/ folder) and return its
    manifest. Starting a lab already started keeps the learner's work as it is."""
    dest = exercise_dir(slug)
    src = LABS_DIR / slug
    if not (src / "exercise.json").is_file():
        raise ExerciseError("There is no such lab.", 404)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if sum(1 for d in dest.parent.iterdir() if d.is_dir()) >= MAX_EXERCISES:
            raise ExerciseError(f"You already have {MAX_EXERCISES} exercises; remove one to start another.", 413)
        try:
            shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".hidden", "__pycache__", ".pytest_cache"))
        except FileExistsError:
            pass  # started twice at once: the other request is copying it
    return manifest(slug)


# At most two runs on the whole server at once, and one per learner.
_run_slots = threading.BoundedSemaphore(2)
_running: set[str] = set()
_running_lock = threading.Lock()


def run(slug: str, target: str, path: str = "") -> dict:
    """Run the exercise's tests (target="tests") or one Python file of it (target="file")
    in the sandbox. See sandbox.run_project for the result's shape."""
    from . import sandbox

    root = exercise_dir(slug)
    m = manifest(slug)
    if target not in ("tests", "file"):
        raise ExerciseError("Choose to run the tests or a file.")
    rel = ""
    if target == "file":
        p = exercise_path(slug, path)
        if p.suffix != ".py" or not p.is_file():
            raise ExerciseError("Open a Python file to run it.")
        rel = p.relative_to(root.resolve()).as_posix()
    who = str(config.paths().home)
    with _running_lock:
        if who in _running:
            raise ExerciseError("A run is already going. Wait for it to finish.", 429)
        _running.add(who)
    try:
        if not _run_slots.acquire(timeout=30):
            raise ExerciseError("The server is busy. Try again in a moment.", 429)
        try:
            return sandbox.run_project(root, target=target, path=rel, test_timeout=m["test_timeout_s"])
        finally:
            _run_slots.release()
    finally:
        with _running_lock:
            _running.discard(who)
