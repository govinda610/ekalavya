"""Multi-file exercises ("labs"): a folder of code and tests the learner edits and runs.

A shipped lab lives in the package at `exercises/<slug>/`, with `.hidden/` holding the reference
solution and the hidden tests. Starting a lab copies it, WITHOUT `.hidden/`, into the learner's
own workspace at `exercises/<slug>/` (the workspace is per account, and confined to the
account's folder when deployed). The tutor writes its own exercises straight into that folder,
with their `.hidden/` beside them; `prepare` proves such an exercise works before it is opened.
Every file access goes through `exercise_path`, the one place that confines a path to one
exercise folder. `.ek/` in the learner's folder is ours: `state.json` (the timed round, the last
test run, hints used) and, for a tutor-made exercise, `starter/`, its untouched first version.
"""

from __future__ import annotations

import contextlib
import difflib
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import tempfile
import threading
import time
from pathlib import Path

from . import config
from .workspace import workspace_dir

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")
LABS_DIR = Path(__file__).parent / "exercises"
KIND_NAMES = {"debug": "Find the bug", "implementation": "Build it", "dsa": "Algorithms", "takehome": "Take-home"}
KINDS = tuple(KIND_NAMES)
_KIND_WORDS = {"debug": "debugging", "implementation": "implement", "dsa": "dsa data structures leetcode",
               "takehome": "takehome project"}  # other names people search for
READONLY = ("README.md", "exercise.json")  # the brief and the manifest are not the learner's to edit
WRITABLE_EXT = (".py", ".md", ".txt", ".json", ".jsonl", ".csv", ".toml", ".ini", ".cfg", ".yaml", ".yml", ".sql")
MAX_FILE_BYTES = 200_000
MAX_FILES = 150
MAX_TOTAL_BYTES = 3_000_000
MAX_EXERCISES = 80
GRACE_SECONDS = 60  # after a timed round's deadline: time for the last save and submit to arrive
# Files that could change how the tests run. Extra ones the learner added are left out of a graded run.
TEST_SETUP_FILES = ("conftest.py", "pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml", "pytest.py",
                    "ek_report.py", "sitecustomize.py", "usercustomize.py")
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
    minutes = m.get("time_limit_min")
    if minutes is not None and (not isinstance(minutes, (int, float)) or not 1 <= minutes <= 480):
        errors.append("'time_limit_min' must be a number from 1 to 480, or null")
    rubric = m.get("rubric") or []
    if not isinstance(rubric, list) or not all(
            isinstance(c, dict) and c.get("id") and c.get("description") for c in rubric):
        errors.append("'rubric' must be a list of {\"id\", \"description\", \"weight\"}")
    if m.get("kind") == "takehome" and not rubric:
        errors.append("a take-home needs a 'rubric'")
    from . import lab_downloads

    for read in (lab_downloads.packages, lab_downloads.repos):
        try:
            read(m)
        except ExerciseError as e:
            errors.append(str(e).rstrip("."))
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


def _limits(m: dict) -> tuple[int, int]:
    """The most files and bytes this exercise may hold: more when it brings a repository along."""
    from . import lab_downloads

    n = len(m.get("repos") or [])
    return MAX_FILES + n * lab_downloads.MAX_REPO_FILES, MAX_TOTAL_BYTES + n * lab_downloads.MAX_REPO_BYTES


def _is_protected(rel: str, m: dict) -> bool:
    """`protected` entries ending in '/' are folders; others match a path or a file name."""
    return any(rel.startswith(p) if p.endswith("/") else rel == p or rel.rsplit("/", 1)[-1] == p
               for p in m["protected"])


def _given(slug: str, rel: str, m: dict) -> bool:
    """A test, fake or set-up file that came with the exercise (not one the learner added there)."""
    if not _is_protected(rel, m):
        return False
    try:
        return (starter_dir(slug) / rel).is_file()
    except ExerciseError:
        return True  # not opened yet: the tutor is still writing it


def tree(slug: str) -> list[dict]:
    """Every visible file of the exercise: path, size, mtime_ns, protected, readonly."""
    root = exercise_dir(slug)
    m = manifest(slug)
    files = []
    for dirpath, dirnames, filenames in os.walk(root):  # does not follow symlinked folders
        dirnames[:] = sorted(d for d in dirnames if not _skipped(d))
        for name in sorted(filenames):
            p = Path(dirpath) / name
            rel = p.relative_to(root).as_posix()
            if _skipped(name) or p.is_symlink() or rel == "exercise.json":  # it holds the hints
                continue
            st = p.stat()
            files.append({"path": rel, "size": st.st_size, "mtime_ns": str(st.st_mtime_ns),
                          "protected": _given(slug, rel, m), "readonly": rel in READONLY})
    return files


def read_file(slug: str, rel: str) -> dict:
    p = exercise_path(slug, rel)
    if not p.is_file() or rel == "exercise.json":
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
    _refuse_after_deadline(slug)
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
    max_files, max_bytes = _limits(manifest(slug))
    if old is None and len(files) >= max_files:
        raise ExerciseError(f"An exercise can have at most {max_files} files.", 413)
    if sum(f["size"] for f in files) - (old["size"] if old else 0) + len(data) > max_bytes:
        raise ExerciseError(f"This exercise is too big (the limit is {max_bytes // 1_000_000} MB).", 413)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return {"path": rel, "mtime_ns": str(p.stat().st_mtime_ns)}


def delete_file(slug: str, rel: str) -> None:
    p = exercise_path(slug, rel)
    _refuse_after_deadline(slug)
    if not p.is_file():
        raise ExerciseError("There is no such file.", 404)
    if rel in READONLY or _given(slug, rel, manifest(slug)):
        raise ExerciseError("This file is part of the exercise, so it cannot be deleted.", 403)
    p.unlink()


def rename_file(slug: str, rel: str, to: str) -> dict:
    src, dest = exercise_path(slug, rel), exercise_path(slug, to)
    m = manifest(slug)
    _refuse_after_deadline(slug)
    if not src.is_file():
        raise ExerciseError("There is no such file.", 404)
    if any(r in READONLY or _given(slug, r, m) for r in (rel, to)):
        raise ExerciseError("This file is part of the exercise, so it cannot be renamed.", 403)
    if dest.suffix.lower() not in WRITABLE_EXT:
        raise ExerciseError("Use a text file ending, such as .py, .md or .json.", 415)
    if dest.exists():
        raise ExerciseError("There is already a file with that name.", 409)
    dest.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dest)
    return {"path": to, "mtime_ns": str(dest.stat().st_mtime_ns)}


# --- our own notes on an exercise (.ek/state.json) ------------------------------------------

_state_lock = threading.Lock()


def state(slug: str) -> dict:
    try:
        return json.loads((exercise_dir(slug) / ".ek" / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _set_state(slug: str, **changes) -> dict:
    """Merge `changes` into the exercise's state; a value of None removes that key."""
    with _state_lock:
        s = {k: v for k, v in {**state(slug), **changes}.items() if v is not None}
        folder = exercise_dir(slug) / ".ek"
        folder.mkdir(exist_ok=True)
        tmp = folder / f"state.{threading.get_ident()}.tmp"
        tmp.write_text(json.dumps(s), encoding="utf-8")
        tmp.replace(folder / "state.json")
    return s


def round_running(slug: str) -> bool:
    """A timed round was started and not submitted yet (its time may already be up)."""
    return bool(state(slug).get("round"))


def _refuse_after_deadline(slug: str) -> None:
    r = state(slug).get("round")
    if r and time.time() > r["deadline"] + GRACE_SECONDS:
        raise ExerciseError("Time is up for this round. Submit it to see your result.", 403, time_up=True)


# --- the untouched starter, and going back to it ----------------------------------------------

def is_shipped(slug: str) -> bool:
    return bool(SLUG_RE.match(slug or "")) and (LABS_DIR / slug / "exercise.json").is_file()


def starter_dir(slug: str) -> Path:
    """The exercise as it was before the learner touched it."""
    folder = LABS_DIR / slug if is_shipped(slug) else exercise_dir(slug) / ".ek" / "starter"
    if not folder.is_dir():
        raise ExerciseError("There is no such exercise.", 404)
    return folder


def hidden_dir(slug: str) -> Path:
    return (LABS_DIR / slug if is_shipped(slug) else exercise_dir(slug)) / ".hidden"


def _ignore():
    return shutil.ignore_patterns(".hidden", ".ek", "__pycache__", ".pytest_cache")


def _refuse_symlinks(folder: Path) -> None:
    """A link in the folder would be followed when it is copied into the sandbox."""
    for dirpath, dirnames, filenames in os.walk(folder):
        if any((Path(dirpath) / n).is_symlink() for n in dirnames + filenames):
            raise ExerciseError("This exercise contains a link to another file, which is not allowed.")


def search(slug: str, text: str) -> list[dict]:
    """Every line of the exercise that contains `text` (upper and lower case alike)."""
    manifest(slug)
    wanted, found = (text or "").strip().lower(), []
    if len(wanted) < 2:
        return []
    for rel, content in _files(exercise_dir(slug)).items():
        if rel != "exercise.json":
            found += [{"path": rel, "line": n, "text": line.strip()[:200]}
                      for n, line in enumerate(content.splitlines(), 1) if wanted in line.lower()]
    return found[:200]


def starter_text(slug: str, rel: str) -> str:
    """The first version of one file, for "what did I change"; "" for a file the learner added."""
    exercise_path(slug, rel)  # refuses anything that is not a plain path inside an exercise
    p = starter_dir(slug) / rel
    return p.read_text(encoding="utf-8") if p.is_file() and rel != "exercise.json" else ""


def reset(slug: str, rel: str = "") -> None:
    """Put one file, or with no `rel` the whole exercise, back to how it started."""
    root, starter = exercise_dir(slug), starter_dir(slug)
    manifest(slug)
    _refuse_after_deadline(slug)
    if rel:
        p = exercise_path(slug, rel)
        if not (starter / rel).is_file():
            raise ExerciseError("You added this file yourself, so there is no first version of it.", 404)
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(starter / rel, p)
        return
    for child in root.iterdir():
        if child.name in (".ek", ".hidden"):
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    shutil.copytree(starter, root, ignore=_ignore(), dirs_exist_ok=True)


def delete_exercise(slug: str) -> None:
    """Remove the learner's copy. A shipped lab can be started again; a tutor-made one is gone."""
    root = exercise_dir(slug)
    if root.is_symlink() or not root.is_dir():
        raise ExerciseError("There is no such exercise.", 404)
    try:
        m = manifest(slug)
    except ExerciseError:
        m = {}
    shutil.rmtree(root)
    from . import lab_downloads

    lab_downloads.drop_unused(m)


# --- the list, and starting ---------------------------------------------------------------------

def _summary(folder: Path) -> str:
    """The README's first paragraph, for the lab list."""
    try:
        paras = (folder / "README.md").read_text(encoding="utf-8").split("\n\n")
    except OSError:
        return ""
    return next((" ".join(p.split()) for p in paras if p.strip() and not p.lstrip().startswith("#")), "")


def _missing(m: dict) -> str:
    """Say what this exercise needs that is not here ("" when it can run)."""
    from . import lab_downloads

    if lab_downloads.missing({"packages": m.get("packages")}, exercise_dir(m["slug"])):
        return "Needs packages that are not downloaded yet. Ask Ekalavya to open this lab; you will be asked first."
    names = [n for n in m.get("needs") or [] if importlib.util.find_spec(n) is None]
    return f"Needs {', '.join(names)}, which is not installed on this server." if names else ""


def _card(m: dict, folder: Path, made_for_you: bool) -> dict:
    slug = m["slug"]
    s = state(slug)
    summary, firms = _summary(folder), m.get("reported_at") or []
    search = " ".join([slug, m["title"], KIND_NAMES[m["kind"]], _KIND_WORDS[m["kind"]], f"level {m['difficulty']}",
                       summary, *m["concepts"], *firms, "made for you" if made_for_you else ""]).lower()
    return {"slug": slug, "title": m["title"], "kind": m["kind"], "difficulty": m["difficulty"],
            "time_limit_min": m.get("time_limit_min"), "concepts": m["concepts"],
            "summary": summary, "search": search, "started": exercise_dir(slug).is_dir(),
            "reported_at": firms, "source": m.get("source", ""), "missing": _missing(m),
            "made_for_you": made_for_you, "round": s.get("round"), "last_result": s.get("last_result")}


def search_labs(query: str) -> list[dict]:
    """The labs whose name, brief, kind, level, ideas or firms have every word of the query (or a word
    that starts with it), in list order. An empty query finds them all. The page does the same."""
    words = [re.compile(r"\b" + w) for w in re.findall(r"\w+", (query or "").lower())]
    return [x for x in list_labs() if all(w.search(x["search"]) for w in words)]


def list_labs() -> list[dict]:
    """The labs shipped with the app, easier first, then the exercises the tutor made for this learner."""
    labs = sorted((_card(load_manifest(folder), folder, False) for folder in LABS_DIR.iterdir()
                   if (folder / "exercise.json").is_file()), key=lambda x: (x["difficulty"], x["title"]))
    mine = workspace_dir() / "exercises"
    for folder in sorted(mine.iterdir()) if mine.is_dir() else []:
        if is_shipped(folder.name) or not (folder / ".ek" / "starter").is_dir():
            continue  # a shipped lab, or one the tutor has not finished writing
        try:
            labs.append(_card(load_manifest(folder), folder, True))
        except ExerciseError:
            continue
    return labs


def _refuse_too_many() -> None:
    mine = workspace_dir() / "exercises"
    if mine.is_dir() and sum(1 for d in mine.iterdir() if d.is_dir()) >= MAX_EXERCISES:
        raise ExerciseError(f"You already have {MAX_EXERCISES} exercises; delete one in Labs to start another.", 413)


def start_lab(slug: str, timed: bool = False) -> dict:
    """Open an exercise: a shipped lab is copied into the learner's workspace first (never its
    .hidden/ folder). One already started keeps the learner's work, unless `timed`: a timed round
    begins from the untouched starter, with the clock kept here on the server."""
    dest = exercise_dir(slug)
    if not dest.exists():
        if not is_shipped(slug):
            raise ExerciseError("There is no such lab.", 404)
        _refuse_too_many()
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copytree(LABS_DIR / slug, dest, ignore=_ignore())
        except FileExistsError:
            pass  # started twice at once: the other request is copying it
    m = manifest(slug)
    if _missing(m):
        raise ExerciseError(_missing(m), 503)
    if timed and not round_running(slug):
        if not m.get("time_limit_min"):
            raise ExerciseError("This exercise has no time limit, so it cannot be a timed round.")
        reset(slug)
        now = time.time()
        _set_state(slug, round={"started_at": now, "deadline": now + 60 * m["time_limit_min"]},
                   round_result=None, last_run=None, hints_used=None)
    return for_learner(slug)


def stop_round(slug: str) -> dict:
    """Give up a timed round: the clock goes, nothing is graded, the files stay as they are."""
    if round_running(slug):
        _set_state(slug, round=None)
    return for_learner(slug)


def for_learner(slug: str) -> dict:
    """The manifest as the browser gets it: no hint texts, no rubric; plus the round's clock."""
    m, s = manifest(slug), state(slug)
    out = {k: m.get(k) for k in ("slug", "title", "kind", "difficulty", "time_limit_min", "entry",
                                 "open_files", "protected", "concepts")}
    if out["open_files"][:1] != ["README.md"]:  # the brief is always the first thing they see
        out["open_files"] = ["README.md"] + [f for f in out["open_files"] if f != "README.md"]
    return {**out, "hints_total": len(m.get("hints") or []), "hints_used": s.get("hints_used", 0),
            "round": s.get("round"), "now": time.time()}


def next_hint(slug: str) -> dict:
    """Give the next of the exercise's own hints. Each one is counted and reported with the grade."""
    hints = manifest(slug).get("hints") or []
    used = state(slug).get("hints_used", 0)
    if used >= len(hints):
        raise ExerciseError("There are no more hints for this one. Ask Ekalavya in the chat.", 404)
    _set_state(slug, hints_used=used + 1)
    return {"hint": hints[used], "used": used + 1, "total": len(hints)}


# --- running --------------------------------------------------------------------------------------

# At most two runs on the whole server at once, and one per learner.
_run_slots = threading.BoundedSemaphore(2)
_running: set[str] = set()
_running_lock = threading.Lock()


@contextlib.contextmanager
def _run_slot():
    who = str(config.paths().home)
    with _running_lock:
        if who in _running:
            raise ExerciseError("A run is already going. Wait for it to finish.", 429)
        _running.add(who)
    try:
        if not _run_slots.acquire(timeout=30):
            raise ExerciseError("The server is busy. Try again in a moment.", 429)
        try:
            yield
        finally:
            _run_slots.release()
    finally:
        with _running_lock:
            _running.discard(who)


_COMMAND_HELP = "You can run: pytest [options], python <file.py> [arguments], or python -m <module> [arguments]."


def _parse_command(slug: str, command: str) -> tuple[str, str, tuple]:
    """A typed command as (target, path, args). There is no shell: only pytest and python, and the
    words are passed as they are, so pipes and redirects are refused rather than misread."""
    try:
        words = shlex.split(command or "")
    except ValueError:
        raise ExerciseError("That command has an unfinished quote.") from None
    if len(command or "") > 500 or any(set(w) <= set(";|&<>") for w in words if w):
        raise ExerciseError("Pipes, redirects and several commands at once are not available. " + _COMMAND_HELP)
    if words[:3] in (["python", "-m", "pytest"], ["python3", "-m", "pytest"]):
        words = words[2:]
    if words[:1] == ["pytest"]:
        return "tests", "", tuple(words[1:])
    if words[:1] in (["python"], ["python3"]) and len(words) > 1:
        if words[1] == "-m" and len(words) > 2 and re.fullmatch(r"[A-Za-z_][\w.]*", words[2]):
            return "module", words[2], tuple(words[3:])
        if not words[1].startswith("-"):
            return "file", _python_file(slug, words[1]), tuple(words[2:])
    raise ExerciseError(_COMMAND_HELP)


def _python_file(slug: str, rel: str) -> str:
    p = exercise_path(slug, rel)
    if p.suffix != ".py" or not p.is_file():
        raise ExerciseError("Open a Python file to run it.")
    return p.relative_to(exercise_dir(slug).resolve()).as_posix()


def _sandboxed(folder: Path, m: dict, **kw) -> dict:
    """Run an exercise's code with the packages and repositories it asked for."""
    from . import lab_downloads, sandbox

    packages = lab_downloads.package_dir(m)
    return sandbox.run_project(folder, test_timeout=m["test_timeout_s"],
                               packages=os.path.realpath(packages) if packages else "",
                               repos=tuple(r["folder"] for r in lab_downloads.repos(m)), **kw)


def run(slug: str, target: str, path: str = "", test: str = "", command: str = "") -> dict:
    """Run the exercise's tests (target="tests", or just the one named by `test`), one Python file
    of it ("file"), or a typed command ("command"), in the sandbox. See sandbox.run_project for
    the result's shape. The last test run is remembered so the tutor can see it."""
    root = exercise_dir(slug)
    m = manifest(slug)
    _refuse_after_deadline(slug)
    args: tuple = ()
    if target == "command":
        target, path, args = _parse_command(slug, command)
    elif target == "file":
        path = _python_file(slug, path)
    elif target == "tests":
        if test:
            rel, _, name = test.partition("::")
            _python_file(slug, rel)
            if not name or name.startswith("-"):
                raise ExerciseError("That is not a test in this exercise.")
            args = (test,)
    else:
        raise ExerciseError("Choose to run the tests or a file.")
    _refuse_symlinks(root)
    with _run_slot():
        # a repository's own tests are not the exercise's
        only = ("tests",) if target == "tests" and not args and m.get("repos") else ()
        r = _sandboxed(root, m, target=target, path=path, args=args or only)
    if target == "tests":
        failing = [{"id": t["id"], "message": t.get("message", "")[:600], "crash": t.get("crash")}
                   for t in r["tests"] if t["outcome"] not in ("passed", "skipped")]
        _set_state(slug, last_run={"at": time.time(), "what": " ".join(args) or "all tests",
                                   "passed": r["summary"]["passed"], "total": len(r["tests"]),
                                   "failing": failing[:20],
                                   "problem": "" if r["tests"] else r["stderr"][-600:]})
    return r


# --- submitting: hidden tests on a clean copy -------------------------------------------------------

def _files(folder: Path) -> dict[str, str]:
    """Every visible text file under `folder` by relative path."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = sorted(d for d in dirnames if not _skipped(d))
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if not _skipped(name) and not p.is_symlink():
                out[p.relative_to(folder).as_posix()] = p.read_text(encoding="utf-8", errors="replace")
    return out


def changes(slug: str) -> str:
    """The learner's work as one unified diff against the starter."""
    old, new = _files(starter_dir(slug)), _files(exercise_dir(slug))
    parts = []
    for rel in sorted(old.keys() | new.keys()):
        if old.get(rel) != new.get(rel):
            parts += difflib.unified_diff((old.get(rel) or "").splitlines(), (new.get(rel) or "").splitlines(),
                                          f"starter/{rel}", f"theirs/{rel}", lineterm="")
    return "\n".join(parts)


def _build_submission(slug: str, dest: Path, m: dict) -> None:
    """The learner's copy with the exercise's own tests, fakes and test set-up put back, so editing
    a test or adding a conftest.py cannot change the result."""
    starter = starter_dir(slug)
    shutil.copytree(exercise_dir(slug), dest, ignore=_ignore())

    def ours(rel: str) -> bool:
        return _is_protected(rel, m) or rel.rsplit("/", 1)[-1] in TEST_SETUP_FILES

    for rel in _files(dest):
        if ours(rel):
            (dest / rel).unlink()
    for rel in _files(starter):
        if ours(rel):
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(starter / rel, dest / rel)


def _count_tests(*folders: Path) -> int:
    return sum(len(re.findall(r"^\s*(?:async\s+)?def test_", p.read_text(encoding="utf-8"), re.M))
               for f in folders if f.is_dir() for p in f.rglob("test_*.py"))


# The folders are named so that a `testpaths` line in an exercise's pytest.ini cannot leave any out.
_ALL_TESTS = ("tests", "tests_hidden")


def _graded_run(slug: str) -> dict:
    """Run the visible and hidden tests on a clean copy of the learner's work. Returns the counts,
    the failures, and what a rubric judge needs (the diff and NOTES.md)."""
    starter, hidden = starter_dir(slug), hidden_dir(slug) / "tests_hidden"
    m = load_manifest(exercise_dir(slug)) if not is_shipped(slug) else load_manifest(starter)
    _refuse_symlinks(exercise_dir(slug))
    work = changes(slug)
    with _run_slot(), tempfile.TemporaryDirectory(prefix="eklavya-submit-") as tmp:
        proj = Path(tmp) / "proj"
        _build_submission(slug, proj, m)
        r = _sandboxed(proj, m, args=_ALL_TESTS, overlays=((hidden, "tests_hidden"),))
    if not r["tests"] and "Sandbox unavailable" in r["stderr"]:
        raise ExerciseError(r["stderr"], 503)
    # a broken import reports one error for a whole test file: count the tests it should have had
    total = max(len(r["tests"]), _count_tests(starter / "tests", hidden))
    failed = [t for t in r["tests"] if t["outcome"] not in ("passed", "skipped")]
    passed = r["summary"]["passed"] + r["summary"]["skipped"]
    seen = {k: [t for t in r["tests"] if t["id"].startswith("tests_hidden/") == (k == "hidden")]
            for k in ("visible", "hidden")}
    notes = exercise_dir(slug) / "NOTES.md"
    return {
        "at": time.time(), "passed": passed, "total": total, "all_passed": total > 0 and passed == total,
        "visible": [sum(t["outcome"] == "passed" for t in seen["visible"]), len(seen["visible"])],
        "hidden": [sum(t["outcome"] == "passed" for t in seen["hidden"]), len(seen["hidden"])],
        "failed": [{"id": t["id"], "message": (t.get("message") or "").split("\n")[0][:300],
                    "concepts": t.get("concepts") or []} for t in failed],
        "problem": "" if r["tests"] else r["stderr"][-600:],
        "changes": work, "notes": notes.read_text(encoding="utf-8", errors="replace") if notes.is_file() else "",
        "work_hash": hashlib.sha256(work.encode()).hexdigest()[:16],
    }


def submit(slug: str) -> dict:
    """The learner pressed Submit. In a timed round this ends it and keeps the result, so what they
    change afterwards does not count. Recording it as a grade is the tutor's next step (`grade`)."""
    manifest(slug)
    r = _graded_run(slug)
    running = state(slug).get("round")
    r["timed"] = bool(running)
    summary = {k: r[k] for k in ("at", "passed", "total", "all_passed", "timed")}
    if running:
        r["seconds"] = round(min(r["at"], running["deadline"]) - running["started_at"], 1)
        _set_state(slug, round=None, round_result=r, last_result=summary)
    else:
        _set_state(slug, last_result=summary)
    return r


def result_to_grade(slug: str) -> dict:
    """What `grade` records: a finished timed round's stored result, or a fresh graded run."""
    s = state(slug)
    if s.get("round"):
        if time.time() <= s["round"]["deadline"]:
            raise ExerciseError("their timed round is still running. Let them press Submit.")
        return submit(slug)  # time ran out with the page closed; saves have been refused since
    r = s.get("round_result") or _graded_run(slug)
    if r["work_hash"] == s.get("graded_hash"):
        raise ExerciseError("this exact version of their work was already graded.")
    return r


def mark_graded(slug: str, r: dict) -> None:
    _set_state(slug, round_result=None, graded_hash=r["work_hash"],
               last_result={k: r.get(k) for k in ("at", "passed", "total", "all_passed", "timed")})


# --- opening an exercise the tutor wrote ---------------------------------------------------------

def prepare(slug: str) -> str:
    """Prove a tutor-made exercise works, then keep its untouched starter. Raises ExerciseError with
    what to fix. The starter must fail at least one visible test (and import cleanly); with the
    reference solution on top, every visible and hidden test must pass; both twice, the same way."""
    root = exercise_dir(slug)
    if (root / ".ek" / "starter").is_dir():
        return "already checked"
    if not root.is_dir():
        raise ExerciseError(f"there is no exercise folder /workspace/exercises/{slug}/.", 404)
    m = manifest(slug)
    _refuse_symlinks(root)
    solution, hidden = root / ".hidden" / "solution", root / ".hidden" / "tests_hidden"
    if not solution.is_dir():
        raise ExerciseError("write the reference solution under .hidden/solution/ (same paths as the files it replaces).")
    if not (root / "README.md").is_file() or not any((root / "tests").glob("test_*.py")):
        raise ExerciseError("it needs a README.md (the brief) and visible tests in tests/test_*.py.")
    if not any(hidden.glob("test_*.py")):
        raise ExerciseError("it needs hidden tests in .hidden/tests_hidden/test_*.py: the README's rules on other inputs.")
    if m["kind"] == "takehome" and not (root / ".hidden" / "rubric.md").is_file():
        raise ExerciseError("a take-home needs .hidden/rubric.md: what a strong submission looks like.")
    mine = root.parent
    if sum(1 for d in mine.iterdir() if d.is_dir()) > MAX_EXERCISES:
        raise ExerciseError(f"they already have {MAX_EXERCISES} exercises; ask them to delete one in Labs.")
    sizes = [p.stat().st_size for p in root.rglob("*") if p.is_file()]
    max_files, max_bytes = _limits(m)
    if len(sizes) > max_files or sum(sizes) > max_bytes:
        raise ExerciseError(f"it is too big (at most {max_files} files and {max_bytes // 1_000_000} MB).")

    def outcomes(overlays):
        r = _sandboxed(root, m, overlays=overlays, args=_ALL_TESTS if overlays else ("tests",))
        if not r["tests"]:
            raise ExerciseError("no test ran: " + (r["stderr"] or r["stdout"])[-600:])
        return {t["id"]: t for t in r["tests"]}

    def lines(tests):
        return "; ".join(f"{t['id']}: {(t.get('message') or t['outcome']).splitlines()[0][:200]}" for t in tests[:5])

    def same(a, b):
        return {k: t["outcome"] for k, t in a.items()} == {k: t["outcome"] for k, t in b.items()}

    solved = ((solution, ""), (hidden, "tests_hidden"))
    with _run_slot():
        starter = outcomes(())
        broken = [t for t in starter.values() if "::" not in t["id"]]
        if broken:
            raise ExerciseError("the starter must import cleanly so its tests can run: " + lines(broken))
        if all(t["outcome"] == "passed" for t in starter.values()):
            raise ExerciseError("the starter already passes every visible test, so there is nothing to do.")
        good = outcomes(solved)
        bad = [t for t in good.values() if t["outcome"] != "passed"]
        if bad:
            raise ExerciseError("your reference solution fails: " + lines(bad))
        if not same(starter, outcomes(())) or not same(good, outcomes(solved)):
            raise ExerciseError("the tests gave different results on two runs. Remove real time, real threads "
                                "racing and randomness (use fakes with a fixed clock and seed).")
    shutil.copytree(root, root / ".ek" / "starter", ignore=_ignore())
    failing = sum(t["outcome"] != "passed" for t in starter.values())
    return (f"the starter fails {failing} of {len(starter)} visible tests; the reference passes all {len(good)}, "
            f"{len(good) - len(starter)} of them hidden")
