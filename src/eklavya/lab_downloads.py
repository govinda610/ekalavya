"""What a lab needs from the internet: Python packages and GitHub repositories.

A lab's exercise.json may list `packages` (names on PyPI, with an optional version) and `repos`
({"url", "ref", "folder", "only"}). Nothing is fetched until the learner has seen the list with
its sizes and agreed (tools.open_exercise asks them). A `repos` entry with "project" instead of a url
is the learner's own project, copied from the code they already gave (project_code.py), so it needs
no download and no question.

Packages: exact versions are resolved first, that lock is what the learner agrees to, and the same
lock is installed. Only ready-made wheels are used, so no install script runs, and a release must
be a week old, because hijacked ones are usually found within days. They go to a folder of their
own, one per list of packages, never into the app's environment.

Repositories: public ones on GitHub, as a plain copy of one version without its history.
"""

from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from pathlib import Path

from . import config
from .exercises import ExerciseError
from .workspace import workspace_dir

MIN_AGE_DAYS = 7
MAX_PACKAGES_BYTES = 500_000_000
MAX_ARCHIVE_BYTES = 100_000_000
MAX_REPO_BYTES = 10_000_000
MAX_REPO_FILES = 1000
_LOCK_FRESH_SECONDS = 24 * 3600
_REPO_URL = re.compile(r"https://github\.com/([A-Za-z0-9][\w.-]*)/([\w.-]+?)(?:\.git)?/?")


def _allowed() -> bool:
    """On for a local install. A shared server has to switch it on: it costs everyone's disk."""
    return os.environ.get("EKLAVYA_LAB_DOWNLOADS", "0" if config.DEPLOYED else "1") not in ("0", "", "false")


def _root() -> Path:
    return config.data_root() / "lab-packages"


# --- reading the manifest -----------------------------------------------------------------------

def packages(m: dict) -> list[str]:
    from packaging.requirements import InvalidRequirement, Requirement

    out = []
    for text in m.get("packages") or []:
        try:
            r = Requirement(text)
        except (InvalidRequirement, TypeError):
            raise ExerciseError(f"'packages': {text!r} is not a package name with an optional version.") from None
        if r.url:
            raise ExerciseError(f"'packages': {r.name} must come from PyPI, not from an address.")
        out.append(str(r))
    return sorted(out)


def repos(m: dict) -> list[dict]:
    out = []
    for r in m.get("repos") or []:
        r = r if isinstance(r, dict) else {}
        project = str(r.get("project") or "")
        url = _REPO_URL.fullmatch(str(r.get("url") or ""))
        ref, folder, only = str(r.get("ref") or ""), str(r.get("folder") or "repo"), r.get("only") or []
        if not project and not url:
            raise ExerciseError("'repos': 'url' must look like https://github.com/owner/name.")
        if not project and not re.fullmatch(r"[\w][\w./-]{0,99}", ref) or not project and ".." in ref:
            raise ExerciseError("'repos': 'ref' must be a commit or a release tag, so the lab never changes.")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", folder) or folder in ("src", "tests", "tests_hidden", "fakes"):
            raise ExerciseError("'repos': 'folder' must be a simple lower-case name other than src, tests or fakes.")
        if not isinstance(only, list) or not all(isinstance(p, str) and p.strip("/") for p in only):
            raise ExerciseError("'repos': 'only' must be a list of folders or files of the repository.")
        out.append({"name": project or f"{url[1]}/{url[2]}", "project": bool(project), "ref": ref, "folder": folder, "only": [p.strip("/") for p in only]})
    if len({r["folder"] for r in out}) != len(out):
        raise ExerciseError("'repos': each repository needs its own 'folder'.")
    return out


def _key(wanted: list[str]) -> str:
    return hashlib.sha256("\n".join([sys.version[:4], sys.platform, *wanted]).encode()).hexdigest()[:16]


def package_dir(m: dict) -> Path | None:
    """Where this lab's packages are (or will be) installed; None when it lists none."""
    wanted = packages(m)
    return _root() / _key(wanted) if wanted else None


def missing(m: dict, folder: Path) -> bool:
    d = package_dir(m)
    return bool(d and not d.is_dir()) or any(not (folder / r["folder"]).is_dir() for r in repos(m))


# --- what would be downloaded ----------------------------------------------------------------------

def _uv(*args: str, timeout: int) -> None:
    uv = os.environ.get("UV") or shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    cache = ["--no-cache"] if config.DEPLOYED else []
    env = {"PATH": "/usr/bin:/bin", "HOME": str(Path.home())}  # no keys, no index settings of the app's
    try:
        r = subprocess.run([uv, "pip", *args, "--no-config", "--default-index", "https://pypi.org/simple",
                            "--only-binary", ":all:", "--python", sys.executable, *cache],
                           capture_output=True, text=True, timeout=timeout, env=env, cwd=_root())
    except FileNotFoundError:
        raise ExerciseError("packages cannot be installed here: the `uv` program is missing.", 503) from None
    except subprocess.TimeoutExpired:
        raise ExerciseError("the package download took too long. Try again.", 503) from None
    if r.returncode:
        raise ExerciseError("the packages could not be installed: " + r.stderr.strip()[-600:])


def _locked(wanted: list[str]) -> Path:
    """The exact versions for `wanted`. Kept for a day, so what is installed is what was agreed to."""
    lock = _root() / f"pylock.{_key(wanted)}.toml"
    if lock.is_file() and time.time() - lock.stat().st_mtime < _LOCK_FRESH_SECONDS:
        return lock
    _root().mkdir(parents=True, exist_ok=True)
    before = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=MIN_AGE_DAYS)
    with tempfile.TemporaryDirectory(dir=_root()) as tmp:
        asked, out = Path(tmp) / "in.txt", Path(tmp) / lock.name
        asked.write_text("\n".join(wanted), encoding="utf-8")
        _uv("compile", str(asked), "-o", str(out), "--format", "pylock.toml",
            "--exclude-newer", before.strftime("%Y-%m-%dT%H:%M:%SZ"), timeout=90)
        out.replace(lock)
    return lock


def _locked_packages(lock: Path) -> list[tuple[str, int]]:
    """(name and version, bytes to download) for each package, for this machine's own wheel."""
    from packaging.tags import sys_tags
    from packaging.utils import parse_wheel_filename

    rank = {tag: i for i, tag in enumerate(sys_tags())}
    out = []
    for p in tomllib.loads(lock.read_text(encoding="utf-8"))["packages"]:
        fits = []
        for w in p.get("wheels") or []:
            tags = [rank[t] for t in parse_wheel_filename(w["url"].rsplit("/", 1)[-1])[3] if t in rank]
            if tags:
                fits.append((min(tags), w.get("size") or 0))
        out.append((f"{p['name']} {p['version']}", min(fits)[1] if fits else 0))
    return out


def _mb(size: int) -> str:
    return f"{size / 1e6:.1f} MB" if size >= 100_000 else "under 0.1 MB"


def _repo_size(name: str) -> int:
    """GitHub's own figure, in bytes: the whole history, so more than we fetch. 0 = not known."""
    import requests

    try:
        r = requests.get(f"https://api.github.com/repos/{name}", timeout=15)
    except requests.RequestException:
        return 0
    if r.status_code == 404:
        raise ExerciseError(f"there is no public repository github.com/{name}.")
    return r.json().get("size", 0) * 1000 if r.ok else 0


def plan(m: dict, folder: Path) -> dict | None:
    """What still has to be downloaded for this lab, in words for the learner; None when nothing has."""
    d = package_dir(m)
    away = [r for r in repos(m) if not r["project"] and not (folder / r["folder"]).is_dir()]
    if not away and not (d and not d.is_dir()):
        return None
    if not _allowed():
        raise ExerciseError("this lab needs downloads, and they are switched off on this server. "
                            "Use only the standard library and numpy.")
    lines, why = [], []
    if d and not d.is_dir():
        found = _locked_packages(_locked(packages(m)))
        total = sum(size for _, size in found)
        if total > MAX_PACKAGES_BYTES:
            raise ExerciseError(f"the packages are too big ({_mb(total)}; the limit is {_mb(MAX_PACKAGES_BYTES)}).")
        lines.append(f"Packages from PyPI ({_mb(total)}): " + ", ".join(name for name, _ in found))
        why.append("Unpacked, packages usually take 4 to 8 times that on disk. They get a folder of their own, removed "
                   f"when you delete the lab, and each release is at least {MIN_AGE_DAYS} days old.")
    for r in away:
        size = _repo_size(r["name"])
        lines.append(f"Code from github.com/{r['name']} at {r['ref']}" + (f" (at most {_mb(size)})" if size else ""))
    why.append("This lab runs the downloaded code on this machine.")
    return {"what": "\n".join(lines), "why": " ".join(why)}


# --- fetching -----------------------------------------------------------------------------------------

def fetch(m: dict, folder: Path) -> None:
    """Get everything `plan` listed, and the learner's own project. Each part appears complete or not at all."""
    d = package_dir(m)
    if d and not d.is_dir():
        lock = _locked(packages(m))
        with tempfile.TemporaryDirectory(dir=_root()) as tmp:
            target = Path(tmp) / "packages"
            _uv("install", "-r", str(lock), "--target", str(target), "--compile-bytecode", timeout=600)
            try:
                target.rename(d)
            except OSError:  # another lab with the same packages got there first
                if not d.is_dir():
                    raise
    for r in repos(m):
        if not (folder / r["folder"]).is_dir():
            _copy_project(r, folder) if r["project"] else _fetch_repo(r, folder)


def _copy_project(r: dict, folder: Path) -> None:
    from . import project_code

    names = [rel for rel in project_code.files(r["name"]) if _in_only(rel, r)]
    if not names:
        raise ExerciseError(f"there is no code of the project {r['name']} here" + (" that matches 'only'." if r["only"] else "."))
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".fetch-") as tmp:
        out = Path(tmp) / "repo"
        for rel in names:
            (out / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(project_code.folder(r["name"]) / rel, out / rel)
        out.rename(folder / r["folder"])


def _in_only(rel: str, r: dict) -> bool:
    return not r["only"] or any(rel == p or rel.startswith(p + "/") for p in r["only"])


def repo_archive(name: str, ref: str) -> io.BytesIO:
    """One version of a public repository as a .tar.gz."""
    import requests

    archive = io.BytesIO()
    try:
        with requests.get(f"https://codeload.github.com/{name}/tar.gz/{ref}", stream=True, timeout=60) as got:
            if got.status_code == 404:
                raise ExerciseError(f"there is no public repository github.com/{name}." if ref == "HEAD"
                                    else f"github.com/{name} has no version called {ref}.")
            got.raise_for_status()
            for chunk in got.iter_content(1 << 16):
                archive.write(chunk)
                if archive.tell() > MAX_ARCHIVE_BYTES:
                    raise ExerciseError(f"github.com/{name} is too big to download.")
    except requests.RequestException as e:
        raise ExerciseError(f"github.com/{name} could not be downloaded: {type(e).__name__}.", 503) from None
    archive.seek(0)
    return archive


def _fetch_repo(r: dict, folder: Path) -> None:
    archive = repo_archive(r["name"], r["ref"])
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".fetch-") as tmp:
        out = Path(tmp) / "repo"
        _unpack(archive, out, r)
        out.rename(folder / r["folder"])


def archive_files(archive):
    """(path, size, read) for each plain file. Links and hidden files are left out, and no path can
    lead outside the folder it is written to."""
    with tarfile.open(fileobj=archive, mode="r:gz") as tar:
        for entry in tar:
            parts = entry.name.split("/")[1:]  # the first part is GitHub's own folder name
            rel = "/".join(parts)
            if not entry.isfile() or not parts or any(p in ("", "..") or p.startswith(".") for p in parts):
                continue
            yield rel, entry.size, lambda entry=entry: tar.extractfile(entry).read()


def _unpack(archive, out: Path, r: dict) -> None:
    """Write the files of the archive that the lab asked for."""
    count = total = 0
    for rel, size, read in archive_files(archive):
        if not _in_only(rel, r):
            continue
        count, total = count + 1, total + size
        if count > MAX_REPO_FILES or total > MAX_REPO_BYTES:
            raise ExerciseError(f"github.com/{r['name']} is too big for a lab (at most {MAX_REPO_FILES} files and "
                                f"{_mb(MAX_REPO_BYTES)}). List the folders the lab needs in 'only'.")
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(read())
    if not count:
        raise ExerciseError(f"nothing in github.com/{r['name']} matches 'only'.")


def drop_unused(m: dict) -> None:
    """A lab was deleted: free its packages unless another lab here lists the same ones."""
    d = package_dir(m)
    if not d or not d.is_dir():
        return
    labs = [*config.data_root().glob("users/*/workspace/exercises/*/exercise.json"),
            *workspace_dir().glob("exercises/*/exercise.json")]
    for other in labs:
        try:
            if package_dir(json.loads(other.read_text(encoding="utf-8"))) == d:
                return
        except (OSError, ValueError, AttributeError, ExerciseError):
            continue
    shutil.rmtree(d, ignore_errors=True)
