"""Run the learner's Python safely, and grade it against hidden tests.

The code we run is LLM-authored, so we do NOT trust it. Defences:
  - a **clean environment** — the child never inherits the parent's env, so it
    can't read the API keys that live there (this closes the obvious key-leak);
  - a **throwaway working directory** so relative paths can't touch project files;
  - a **CPU-time limit** (POSIX) plus a wall-clock timeout so it can't spin forever;
  - captured stdout/stderr and honest timing.

On top of that the code runs in a *jail*: **bubblewrap** (`bwrap`) on Linux, the built-in
`sandbox-exec` on macOS. It gets a read-only view of the system + Python and *only* the
throwaway workdir writable, so it cannot read the home directory, the `.env` or the
codebase, or use the network. Without a working jail the code is not run, and the message
says what to install. ``EKLAVYA_SANDBOX_JAIL=off`` runs it with process isolation only
(never on a shared host). The jail only wraps code execution — it never touches the database,
chats, ratings, artifacts, or any learner state.
"""

from __future__ import annotations

import functools
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass

# A minimal environment — deliberately without the parent's variables (API keys!).
_CLEAN_ENV = {"PATH": "/usr/bin:/bin:/usr/local/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
_CPU_SECONDS = 30  # belt-and-suspenders beyond the wall-clock timeout
_FSIZE_BYTES = 64 * 1024 * 1024  # cap file writes so a run can't fill the disk


def _apply_limits() -> None:  # runs in the child, before exec (POSIX only)
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (_CPU_SECONDS, _CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))  # no core dumps
    # Cap total bytes any single file can grow to, so a run can't fill the host disk. (Memory
    # and process-count limits are enforced at the cgroup level by the systemd unit — RLIMIT_AS
    # would break legitimate numpy/torch virtual-memory reservations, so we don't set it here.)
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (_FSIZE_BYTES, _FSIZE_BYTES))
    except (ValueError, OSError):
        pass


NO_JAIL = ("Sandbox unavailable: this code was refused, because nothing here can keep it away from your files. "
           "On Linux install bubblewrap (for example `sudo apt install bubblewrap`), then restart Ekalavya. "
           "`uv run eklavya doctor` shows whether it works.")
_JAIL_MODE = os.environ.get("EKLAVYA_SANDBOX_JAIL", "auto").strip().lower()  # auto | off


def _bwrap_argv(inner: list[str], workdir: str, env_extra: dict | None = None,
                cwd: str | None = None, read_only: str = "", tools: tuple = ()) -> list[str]:
    """Wrap `inner` in a bubblewrap jail: a read-only view of the system + Python,
    ONLY `workdir` writable (and `read_only`, one more folder, and `tools`, the folders of a
    compiler or runtime, readable), no network, and the home dir / .env / codebase simply
    absent from the mount namespace."""
    ro: list[str] = ["--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache"]
    # System dirs — LITERAL paths (do NOT realpath: on usr-merged systems realpath
    # collapses /bin -> /usr/bin and produces broken nested binds). Deliberately NO
    # /etc or /opt — those hold /etc/eklavya.env and the DB/codebase, which must stay
    # invisible to jailed learner code.
    system = ["/usr", "/bin", "/sbin", "/lib", "/lib64", "/lib32", "/libx32"]
    # Python: the venv + interpreter install, incl. the uv parent dir that holds the
    # short-name symlink dir (e.g. cpython-3.12 -> cpython-3.12.14). Guarded so we
    # never bind a broad root or the app/home dir (which would re-expose the DB/.env).
    _ROOTS = {"/", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc", "/opt", "/var", "/home", "/root", "/tmp"}
    py: list[str] = []
    for p in (sys.prefix, sys.base_prefix, os.path.dirname(sys.base_prefix),
              os.path.dirname(os.path.realpath(sys.executable)), *tools):
        rp = os.path.realpath(p) if p else ""
        if rp and rp not in _ROOTS and rp.count("/") >= 3 and os.path.isdir(rp):
            py.append(rp)
    py.sort(key=len)  # parents before children so the nesting skip below works
    bound: list[str] = []
    for src in system + py:
        if not os.path.exists(src):
            continue
        if any(src == b or src.startswith(b.rstrip("/") + "/") for b in bound):
            continue  # already covered by a bound parent — avoid broken nested binds
        bound.append(src)
        ro += ["--ro-bind", src, src]
    return [
        shutil.which("bwrap") or "bwrap", "--unshare-all", "--die-with-parent", "--new-session",
        "--clearenv",
        "--setenv", "PATH", _CLEAN_ENV["PATH"], "--setenv", "LANG", "C.UTF-8",
        "--setenv", "LC_ALL", "C.UTF-8", "--setenv", "HOME", workdir, "--setenv", "TMPDIR", workdir,
        *[a for k, v in (env_extra or {}).items() for a in ("--setenv", k, str(v))],
        *ro, *(x for t in tools if t.startswith("/etc/java-") for x in ("--ro-bind", t, t)),  # a JDK keeps its settings there
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
        *(["--ro-bind", read_only, read_only] if read_only else []),  # after /tmp, which would hide it
        "--bind", workdir, workdir, "--chdir", cwd or workdir,
        "--", *inner,
    ]


def _python_dirs() -> list[str]:
    return sorted({os.path.realpath(p) for p in (sys.prefix, sys.base_prefix)})


def _seatbelt_argv(inner: list[str], workdir: str, read_only: str = "", tools: tuple = ()) -> list[str]:
    """Wrap `inner` in macOS's own sandbox: the same promise as `_bwrap_argv`."""
    def dirs(paths): return " ".join(f'(subpath "{os.path.realpath(p)}")' for p in paths)
    read = ["/usr", "/bin", "/sbin", "/System", "/Library/Frameworks", "/private/etc/ssl", "/private/var/select",
            *_python_dirs(), workdir, *([read_only] if read_only else []), *tools]
    profile = ('(version 1)(deny default)(import "system.sb")'
               "(allow process-exec process-fork signal sysctl-read mach-lookup ipc-posix-sem ipc-posix-shm file-read-metadata)"
               f"(allow file-read* {dirs(read)})"
               f'(allow file-write* {dirs([workdir])} (literal "/dev/null"))')
    return ["/usr/bin/sandbox-exec", "-p", profile, *inner]


def _jail_argv(inner: list[str], workdir: str, env_extra: dict | None = None,
               cwd: str | None = None, read_only: str = "", tools: tuple = ()) -> list[str]:
    if sys.platform == "darwin":
        return _seatbelt_argv(inner, workdir, read_only, tools)
    return _bwrap_argv(inner, workdir, env_extra, cwd, read_only, tools)


@functools.lru_cache(maxsize=1)
def _jail_ok() -> bool:
    """True only if this system has a jail AND a representative jailed run actually works."""
    if _JAIL_MODE == "off" or not shutil.which("sandbox-exec" if sys.platform == "darwin" else "bwrap"):
        return False
    wd = tempfile.mkdtemp(prefix="eklavya-jailprobe-")
    try:
        argv = _jail_argv([sys.executable, "-I", "-c", "import json,os,sys;print('JAILOK')"], wd)
        r = subprocess.run(argv, capture_output=True, text=True, timeout=15)
        return r.returncode == 0 and "JAILOK" in r.stdout
    except Exception:
        return False
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def jail_active() -> bool:
    """Whether learner code is currently being filesystem-jailed (for a self-test)."""
    return _jail_ok()


@dataclass
class RunResult:
    ok: bool
    stdout: str
    stderr: str
    exit_code: int
    seconds: float


def _run_jailed(argv: list[str], workdir: str, *, timeout: float, stdin: str = "",
                env_extra: dict | None = None, cwd: str | None = None, read_only: str = "", tools: tuple = ()) -> RunResult:
    """Run `argv` with only `workdir` writable: inside the jail, or not at all
    (`EKLAVYA_SANDBOX_JAIL=off`: with a clean env and rlimits only). The caller owns `workdir`.

    Output goes to files, not pipes, and the run gets its own process group which is killed
    when the run ends: a learner process that forks a sleeper can neither hold the run open
    nor outlive it."""
    jailed = _JAIL_MODE != "off" and _jail_ok()
    if _JAIL_MODE != "off" and not jailed:
        # Fail CLOSED: the model writes some of this code, and nobody is asked before it runs.
        return RunResult(False, "", NO_JAIL, -1, 0.0)
    env = dict(_CLEAN_ENV, HOME=workdir, TMPDIR=workdir, **(env_extra or {}))
    cmd = _jail_argv(argv, workdir, env_extra, cwd, read_only, tools) if jailed else argv
    start = time.monotonic()
    timed_out = False
    # anonymous temp files: invisible to the learner's code, unlike files in its workdir
    with tempfile.TemporaryFile() as fin, tempfile.TemporaryFile() as fout, tempfile.TemporaryFile() as ferr:
        fin.write(stdin.encode())
        fin.seek(0)
        proc = subprocess.Popen(
            cmd, stdin=fin, stdout=fout, stderr=ferr, env=env, cwd=cwd or workdir,
            start_new_session=True,
            preexec_fn=_apply_limits if os.name == "posix" else None,
        )
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
        try:
            os.killpg(proc.pid, 9)  # the run and anything it left behind
        except (ProcessLookupError, PermissionError):
            pass
        proc.wait()
        seconds = round(time.monotonic() - start, 3)
        stdout, stderr = _read_capped(fout), _read_capped(ferr)
    if timed_out:
        return RunResult(False, stdout, f"Timed out after {timeout:.0f}s.", -1, timeout)
    return RunResult(ok=proc.returncode == 0, stdout=stdout, stderr=stderr,
                     exit_code=proc.returncode, seconds=seconds)


_OUTPUT_CAP = 64 * 1024


def _read_capped(f) -> str:
    f.seek(0)
    data = f.read(_OUTPUT_CAP + 1)
    text = data[:_OUTPUT_CAP].decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    return text + ("\n… (output cut at 64 KB)" if len(data) > _OUTPUT_CAP else "")


def run_python(code: str, stdin: str = "", timeout: float = 8.0) -> RunResult:
    """Execute a snippet in an isolated subprocess; capture output and timing."""
    workdir = tempfile.mkdtemp(prefix="eklavya-run-")
    try:
        return _run_jailed([sys.executable, "-I", "-c", code], workdir, timeout=timeout, stdin=stdin)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _test_harness(code: str, tests: str, token: str) -> str:
    """Build the grading harness. The learner's `code` is exec'd in a controlled namespace
    with SystemExit swallowed — so it can neither skip the tests nor exit early to fake a
    pass — then `tests` run in that same namespace (ANY exception → nonzero exit), and only
    then do WE emit `token`. `code`/`tests`/`token` are embedded via repr() (safe literals)."""
    return (
        "import sys as _s\n"
        "_ns = {}\n"
        "try:\n"
        "    exec(compile(" + repr(code) + ", 'solution', 'exec'), _ns)\n"
        "except SystemExit:\n"
        "    pass\n"
        "except BaseException as _e:\n"
        "    _s.stderr.write('error while loading your code: %r\\n' % (_e,)); _s.exit(1)\n"
        "try:\n"
        "    exec(compile(" + repr(tests) + ", 'tests', 'exec'), _ns)\n"
        "except SystemExit:\n"
        "    _s.stderr.write('the tests did not run to completion\\n'); _s.exit(1)\n"
        "except BaseException as _e:\n"
        "    _s.stderr.write('a test failed: %r\\n' % (_e,)); _s.exit(1)\n"
        "_s.stdout.write(" + repr(token) + ")\n"
    )


def run_tests(code: str, tests: str, timeout: float = 8.0) -> RunResult:
    """Run learner `code`, then `tests` (which use `assert`), and pass ONLY when the tests
    actually run to completion without raising — proven by a per-run RANDOM token our harness
    emits afterwards, which the submission cannot see or guess.

    This closes the old "print the fixed success marker and sys.exit(0) before the tests run"
    spoof: the learner code is exec'd with SystemExit swallowed (it can't skip the tests) and
    the token is random per call (it can't be printed by the submission). A learner using
    CPython frame introspection / os._exit is a far higher bar; the frozen IRT benchmark
    remains the independent credibility backstop.
    """
    token = secrets.token_hex(16)
    result = run_python(_test_harness(code, tests, token), timeout=timeout)
    passed = result.ok and token in result.stdout
    clean_stdout = result.stdout.replace(token, "")
    return RunResult(passed, clean_stdout, result.stderr, result.exit_code, result.seconds)


_REPORT_PLUGIN = os.path.join(os.path.dirname(__file__), "ek_report.py")


def run_project(project_dir, *, target: str = "tests", path: str = "", test_timeout: float = 10,
                overlays: tuple = (), args: tuple = (), packages: str = "", repos: tuple = ()) -> dict:
    """Run a multi-file exercise in the sandbox: its tests under pytest (target="tests"), one of
    its files ("file") or one of its modules ("module"), with extra command-line `args`.

    The project folder is COPIED into a throwaway dir first, so the run can't change the
    learner's saved files. `overlays` are (folder, subpath) pairs copied on top of that copy
    (a reference solution, hidden tests). `path` is the file or module to run; the caller has
    already confined it to the project. `packages` is a folder of installed packages to import from,
    `repos` the project's folders that hold somebody else's repository. Each test gets `test_timeout` seconds
    (pytest-timeout fails just that test); the whole run gets 3x that, at most 60 s.

    Returns {ok, seconds, timed_out, exit_code, stdout, stderr, summary, tests}; `tests` has
    one row per test: {id, file, outcome, duration, message, detail, crash, trace, concepts}."""
    # realpath: on macOS the temp dir is under the /var -> /private/var symlink, and pytest given a
    # --rootdir that differs from its real cwd walks the whole filesystem while collecting
    workdir = os.path.realpath(tempfile.mkdtemp(prefix="eklavya-proj-"))
    try:
        proj = os.path.join(workdir, "proj")
        shutil.copytree(project_dir, proj, symlinks=False,
                        ignore=shutil.ignore_patterns(".ek", ".hidden", "__pycache__", ".pytest_cache"))
        for folder, sub in overlays:
            shutil.copytree(folder, os.path.join(proj, sub), dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
            if sub:  # a package, or pytest refuses a hidden test file named like a visible one
                open(os.path.join(proj, sub, "__init__.py"), "a").close()
        plugin_dir = os.path.join(workdir, "_ek")
        os.mkdir(plugin_dir)
        shutil.copy(_REPORT_PLUGIN, plugin_dir)
        report = os.path.join(workdir, "_ek", f"report-{secrets.token_hex(8)}.jsonl")
        imports = [plugin_dir, f"{proj}/src", proj, *(f"{proj}/{r}{sub}" for r in repos for sub in ("/src", ""))]
        env = {"PYTHONPATH": ":".join(imports + ([packages] if packages else [])), "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHONHASHSEED": "0", "EK_REPORT": report}
        if target == "file":
            argv = [sys.executable, path, *args]
        elif target == "module":
            argv = [sys.executable, "-m", path, *args]
        else:
            argv = [sys.executable, "-m", "pytest", "-p", "ek_report", "-p", "no:cacheprovider",
                    "--rootdir", proj, "-q", f"--timeout={test_timeout:g}", *args]
        wall = min(60.0, 3 * test_timeout)
        r = _run_jailed(argv, workdir, timeout=wall, env_extra=env, cwd=proj, read_only=packages)
        tests = _read_report(report) if target == "tests" else []
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    timed_out = r.exit_code == -1 and r.stderr.startswith("Timed out")
    summary = {k: sum(t["outcome"] == k for t in tests) for k in ("passed", "failed", "error", "skipped")}
    summary["timed_out"] = sum(t["outcome"] == "timed out" for t in tests)
    ok = r.ok if target != "tests" else (bool(tests) and summary["passed"] + summary["skipped"] == len(tests))
    return {"ok": ok, "seconds": r.seconds, "timed_out": timed_out, "exit_code": r.exit_code,
            "stdout": r.stdout, "stderr": r.stderr, "summary": summary, "tests": tests}


def _read_report(report: str) -> list[dict]:
    """Fold the plugin's JSON lines into one row per test, in run order. A test that started
    but never finished was killed by the overall time limit, so it is reported as timed out."""
    import json

    rows: dict[str, dict] = {}
    try:
        with open(report, encoding="utf-8") as f:
            lines = [json.loads(x) for x in f if x.strip()]
    except (OSError, ValueError):
        return []
    for line in lines:
        tid = line.get("id", "")
        if line.get("event") == "start":
            rows.setdefault(tid, {"id": tid, "file": tid.split("::")[0], "outcome": "timed out",
                                  "duration": None, "message": "This test was still running when the time ran out.",
                                  "detail": "", "crash": None, "trace": [], "concepts": []})
            continue
        row = rows.setdefault(tid, {"id": tid, "file": tid.split("::")[0]})
        if row.get("outcome") in ("failed", "error") and line["outcome"] not in ("failed", "error"):
            continue  # a passing teardown never hides a failure
        row.update({"outcome": line["outcome"], "duration": line.get("duration"),
                    "message": line.get("message", ""), "detail": line.get("detail", ""),
                    "crash": line.get("crash"), "trace": line.get("trace", []),
                    "concepts": line.get("concepts", [])})
    return list(rows.values())


def run_script(files: dict[str, str], script: str, *, timeout: float, max_output: int) -> tuple[str, str]:
    """Run one of `files` with the name of a file to write as its argument. Returns (that file's text, problem)."""
    workdir = os.path.realpath(tempfile.mkdtemp(prefix="eklavya-script-"))
    try:
        for name, text in files.items():
            with open(os.path.join(workdir, name), "w", encoding="utf-8") as f:
                f.write(text)
        r = _run_jailed([sys.executable, script, "out"], workdir, timeout=timeout, env_extra={"PYTHONDONTWRITEBYTECODE": "1"}, cwd=workdir)
        try:
            with open(os.path.join(workdir, "out"), encoding="utf-8") as f:
                text = f.read(max_output + 1)
        except (OSError, ValueError):
            text = ""
        if not r.ok or not text or len(text) > max_output:
            return "", r.stderr or "It wrote nothing, or too much."
        return text, ""
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


_CASES_RUNNER = os.path.join(os.path.dirname(__file__), "ek_cases.py")


def run_cases(answer: str, cases: list, *, how: str, limit: float, max_timeouts: int = 2,
              max_output: int = 2_000_000, plan: dict | None = None) -> tuple[list[dict], str]:
    """Run one answer on every case, each in its own process with `limit` seconds. `how` is "stdin" (a
    program that reads its input; a case is that text), "function" (`solution(...)`; a case is the list
    of arguments) or "sql" (one query; a case is {"schema", "rows"}). `plan` (test_langs.plan) is for an
    answer in another language than Python; every case is then the text it reads. After `max_timeouts` cases that ran
    out of time the rest count as too slow. Returns (rows, problem): a row per case with its stdout,
    stderr, result (JSON text, for function and sql), seconds, exit and timed_out."""
    import json

    workdir = os.path.realpath(tempfile.mkdtemp(prefix="eklavya-cases-"))
    try:
        def write(name: str, text: str) -> None:
            path = os.path.join(workdir, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)

        report = f"report-{secrets.token_hex(8)}.json"
        shutil.copy(_CASES_RUNNER, workdir)
        for name, text in (plan["files"] if plan else {"solution.sql" if how == "sql" else "solution.py": answer}).items():
            write(name, text)
        write("job.json", json.dumps({"how": how, "limit": limit, "max_timeouts": max_timeouts,
                                      "max_output": max_output, "cases": cases,
                                      **({k: plan.get(k) for k in ("build", "argv", "memory")} if plan else {})}))
        env = {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0"}
        r = _run_jailed([sys.executable, "ek_cases.py", "job.json", report], workdir,
                        timeout=(max_timeouts + 1) * limit + 3 * len(cases) + (60 if plan else 0),
                        env_extra=env, cwd=workdir, tools=tuple(plan["dirs"]) if plan else ())
        try:
            with open(os.path.join(workdir, report), encoding="utf-8") as f:
                return json.load(f), ""
        except (OSError, ValueError):
            return [], r.stderr or "The run stopped before it finished."
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
