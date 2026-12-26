"""Multi-file exercises: path confinement, limits, manifests, the pytest runner, the shipped labs,
and the /api/ex endpoints with two accounts. Offline; temp homes only."""

import json
import os
import re
import tempfile
import textwrap
import subprocess
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from eklavya import config, exercises, sandbox
from eklavya.exercises import ExerciseError, exercise_path

LAB = "idempotent-payment-agent"
CACHE_LAB = "lru-embedding-cache-stale"


@pytest.fixture
def home(tmp_path):
    token = config._current_home.set(tmp_path / "users" / "me")
    try:
        yield tmp_path / "users" / "me"
    finally:
        config._current_home.reset(token)


def _project(root: Path, files: dict) -> Path:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text))
    return root


# --- exercise_path ------------------------------------------------------------------------

def test_exercise_path_accepts_a_normal_file(home):
    exercises.start_lab(LAB)
    p = exercise_path(LAB, "src/payments/agent.py")
    assert p == (home / "workspace" / "exercises" / LAB / "src/payments/agent.py").resolve()


@pytest.mark.parametrize("rel", [
    "../other/x.py", "src/../../x.py", "/etc/passwd", "src\\agent.py", "a\x00b.py", "",
    ".hidden/solution/src/payments/agent.py", ".ek/state.json", ".git/config", ".env",
    "src/__pycache__/x.pyc", "x" * 300, "a/" + "b" * 120 + ".py", "-p.py", "src//x.py", "./x.py",
])
def test_exercise_path_refuses_escapes_and_hidden_parts(home, rel):
    with pytest.raises(ExerciseError):
        exercise_path(LAB, rel)


@pytest.mark.parametrize("slug", ["../me", "ex/evil", "Ex", "", "-x", "a" * 62, None])
def test_bad_slugs_are_refused(home, slug):
    with pytest.raises(ExerciseError):
        exercise_path(slug, "x.py")


def test_sibling_prefix_exercise_is_not_reachable(home):
    (home / "workspace" / "exercises" / "ex-evil").mkdir(parents=True)
    (home / "workspace" / "exercises" / "ex-evil" / "secret.py").write_text("x")
    (home / "workspace" / "exercises" / "ex").mkdir()
    with pytest.raises(ExerciseError):
        exercise_path("ex", "../ex-evil/secret.py")


def test_symlinks_are_refused(home, tmp_path):
    exercises.start_lab(LAB)
    root = home / "workspace" / "exercises" / LAB
    outside = tmp_path / "outside.py"
    outside.write_text("secret")
    (root / "link.py").symlink_to(outside)
    (root / "linkdir").symlink_to(tmp_path)
    for rel in ("link.py", "linkdir/outside.py"):
        with pytest.raises(ExerciseError):
            exercise_path(LAB, rel)
    with pytest.raises(ExerciseError):
        exercises.write_file(LAB, "link.py", "overwrite")
    assert outside.read_text() == "secret"
    assert "link.py" not in {f["path"] for f in exercises.tree(LAB)}


# --- start, tree, read, write, limits -----------------------------------------------------

def test_start_copies_the_lab_without_hidden_files(home):
    m = exercises.start_lab(LAB)
    assert m["slug"] == LAB and m["entry"] == "src/payments/agent.py"
    root = home / "workspace" / "exercises" / LAB
    assert not (root / ".hidden").exists()
    paths = {f["path"] for f in exercises.tree(LAB)}
    assert {"README.md", "src/payments/agent.py", "tests/test_agent.py", "fakes/payment_api.py"} <= paths
    assert not any("hidden" in p or "solution" in p for p in paths)
    flags = {f["path"]: f for f in exercises.tree(LAB)}
    assert flags["README.md"]["readonly"] and flags["tests/test_agent.py"]["protected"]
    assert not flags["src/payments/agent.py"]["protected"]


def test_start_twice_keeps_the_learners_work(home):
    exercises.start_lab(LAB)
    exercises.write_file(LAB, "src/payments/agent.py", "# mine\n")
    exercises.start_lab(LAB)
    assert exercises.read_file(LAB, "src/payments/agent.py")["text"] == "# mine\n"


def test_catalog_lists_both_labs(home):
    labs = {lab["slug"]: lab for lab in exercises.list_labs()}
    assert {LAB, CACHE_LAB} <= set(labs)
    assert labs[LAB]["summary"] and not labs[LAB]["started"]
    exercises.start_lab(LAB)
    assert {lab["slug"]: lab for lab in exercises.list_labs()}[LAB]["started"]


def test_write_detects_a_conflict_with_if_match(home):
    exercises.start_lab(LAB)
    seen = exercises.read_file(LAB, "src/payments/agent.py")["mtime_ns"]
    time.sleep(0.01)
    exercises.write_file(LAB, "src/payments/agent.py", "# the tutor wrote this\n")  # someone else saves
    with pytest.raises(ExerciseError) as e:
        exercises.write_file(LAB, "src/payments/agent.py", "# mine\n", if_match=seen)
    assert e.value.status == 409 and e.value.extra["mtime_ns"] != seen
    saved = exercises.write_file(LAB, "src/payments/agent.py", "# mine\n", if_match=e.value.extra["mtime_ns"])
    assert exercises.read_file(LAB, "src/payments/agent.py")["mtime_ns"] == saved["mtime_ns"]


def test_write_creates_new_files_and_refuses_readonly_and_binary_kinds(home):
    exercises.start_lab(LAB)
    exercises.write_file(LAB, "src/payments/notes.md", "hello")
    assert exercises.read_file(LAB, "src/payments/notes.md")["text"] == "hello"
    for rel, status in (("README.md", 403), ("exercise.json", 403), ("tool.sh", 415), ("x.pyc", 415)):
        with pytest.raises(ExerciseError) as e:
            exercises.write_file(LAB, rel, "x")
        assert e.value.status == status


def test_size_and_count_limits(home, monkeypatch):
    exercises.start_lab(LAB)
    with pytest.raises(ExerciseError) as e:
        exercises.write_file(LAB, "big.txt", "x" * (exercises.MAX_FILE_BYTES + 1))
    assert e.value.status == 413
    monkeypatch.setattr(exercises, "MAX_FILES", len(exercises.tree(LAB)))
    with pytest.raises(ExerciseError) as e:
        exercises.write_file(LAB, "one-more.py", "x")
    assert e.value.status == 413
    exercises.write_file(LAB, "src/payments/agent.py", "# editing an existing file is still fine\n")
    monkeypatch.setattr(exercises, "MAX_TOTAL_BYTES", 100)
    with pytest.raises(ExerciseError) as e:
        exercises.write_file(LAB, "src/payments/agent.py", "x" * 200)
    assert e.value.status == 413


def test_exercise_count_limit(home, monkeypatch):
    monkeypatch.setattr(exercises, "MAX_EXERCISES", 1)
    exercises.start_lab(LAB)
    with pytest.raises(ExerciseError) as e:
        exercises.start_lab(CACHE_LAB)
    assert e.value.status == 413


def test_reading_a_binary_file_is_refused(home):
    exercises.start_lab(LAB)
    (home / "workspace" / "exercises" / LAB / "blob.bin").write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ExerciseError) as e:
        exercises.read_file(LAB, "blob.bin")
    assert e.value.status == 415


# --- manifest validation ------------------------------------------------------------------

def _valid_manifest(folder: Path) -> dict:
    (folder / "main.py").write_text("")
    return {"slug": folder.name, "title": "T", "kind": "debug", "entry": "main.py",
            "open_files": ["main.py"], "protected": ["tests/"], "concepts": ["Caching"]}


def test_manifest_validation(tmp_path):
    folder = tmp_path / "my-lab"
    folder.mkdir()
    good = _valid_manifest(folder)
    assert exercises.validate_manifest(good, folder)["test_timeout_s"] == 10
    for bad in ({"slug": "other"}, {"kind": "quiz"}, {"title": None}, {"entry": "missing.py"},
                {"open_files": "main.py"}, {"difficulty": 9}, {"test_timeout_s": 600}):
        with pytest.raises(ExerciseError):
            exercises.validate_manifest({**good, **bad}, folder)


def test_shipped_manifests_are_valid():
    for folder in exercises.LABS_DIR.iterdir():
        if (folder / "exercise.json").is_file():
            m = exercises.load_manifest(folder)
            assert (folder / ".hidden" / "solution").is_dir() and (folder / ".hidden" / "tests_hidden").is_dir()
            assert set(m["open_files"]) <= {p.relative_to(folder).as_posix() for p in folder.rglob("*")}


# --- the shipped labs: starter fails the right tests, reference solution passes everything --

def _run_shipped(slug, solution: bool):
    folder = exercises.LABS_DIR / slug
    overlays = ((folder / ".hidden" / "tests_hidden", "tests_hidden"),)
    if solution:
        overlays = ((folder / ".hidden" / "solution", ""),) + overlays
    return sandbox.run_project(folder, overlays=overlays)


@pytest.mark.parametrize("slug, failing", [
    (LAB, {"tests/test_agent.py::test_timeout_after_the_charge_does_not_charge_twice",
           "tests/test_agent.py::test_paying_the_same_order_twice_charges_once",
           "tests/test_agent.py::test_declined_card_is_not_retried",
           "tests/test_retry.py::test_declined_card_is_not_retryable"}),
    (CACHE_LAB, {"tests/test_cache.py::test_reading_an_entry_keeps_it_in_the_cache",
                 "tests/test_concurrency.py::test_invalidate_during_a_slow_embedding_never_serves_the_old_vector",
                 "tests/test_concurrency.py::test_a_slow_old_embedding_does_not_overwrite_a_newer_one"}),
])
def test_starter_fails_exactly_the_planted_tests(slug, failing):
    r = sandbox.run_project(exercises.LABS_DIR / slug)
    assert {t["id"] for t in r["tests"] if t["outcome"] != "passed"} == failing
    assert r["summary"]["failed"] == len(failing) and r["summary"]["passed"] > 0 and not r["ok"]


LABS = sorted(p.parent.name for p in exercises.LABS_DIR.glob("*/exercise.json"))


@pytest.mark.parametrize("slug", LABS)
def test_every_shipped_lab_is_sound(slug):
    """The starter runs but fails something visible; the reference passes every visible and hidden
    test, twice (no flaky timing)."""
    folder = exercises.LABS_DIR / slug
    m = exercises.load_manifest(folder)
    if exercises._missing(m):
        pytest.skip(exercises._missing(m))
    starter = sandbox.run_project(folder, test_timeout=m["test_timeout_s"])["tests"]
    assert all("::" in t["id"] for t in starter), "the starter must import cleanly"
    assert any(t["outcome"] != "passed" for t in starter)
    for _ in range(2):
        r = _run_shipped(slug, solution=True)
        assert r["ok"], [t for t in r["tests"] if t["outcome"] != "passed"]
        assert any(t["id"].startswith("tests_hidden/") for t in r["tests"])


@pytest.mark.parametrize("slug", LABS)
def test_every_shipped_lab_is_complete(slug):
    folder = exercises.LABS_DIR / slug
    m = exercises.load_manifest(folder)
    assert m["concepts"] and m["hints"] and m["time_limit_min"] and m["open_files"][0] == "README.md"
    assert bool(m.get("reported_at")) == bool(m.get("source")), "a claim about a firm needs its source"
    assert not m.get("source") or "https://" in m["source"]
    assert m["kind"] != "takehome" or (folder / ".hidden" / "rubric.md").is_file() and (folder / "NOTES.md").is_file()
    tagged = {t for p in folder.rglob("test_*.py") for t in re.findall(r'mark\.concept\("([^"]+)"\)', p.read_text())}
    assert tagged <= set(m["concepts"]), "a tag that is not in the manifest"
    for p in folder.rglob("*"):
        assert not p.is_file() or p.suffix in exercises.WRITABLE_EXT, p


def test_run_file_runs_the_demo():
    r = sandbox.run_project(exercises.LABS_DIR / LAB, target="file", path="demo.py")
    assert r["ok"] and "['ch_1', 'ch_2']" in r["stdout"]


# --- run_project: report shape, timeouts, reaping, environment ----------------------------

def test_report_has_file_and_line_of_an_assertion_in_a_non_test_module(tmp_path):
    proj = _project(tmp_path / "p", {
        "src/mod/__init__.py": "",
        "src/mod/check.py": """\
            def positive(x):
                assert x > 0, "x must be positive"
                return x
            """,
        "tests/test_mod.py": """\
            from mod.check import positive

            def test_ok():
                assert positive(2) == 2

            def test_bad():
                positive(-1)
            """,
    })
    r = sandbox.run_project(proj)
    rows = {t["id"]: t for t in r["tests"]}
    assert r["summary"] == {"passed": 1, "failed": 1, "error": 0, "skipped": 0, "timed_out": 0}
    bad = rows["tests/test_mod.py::test_bad"]
    assert set(bad) >= {"id", "file", "outcome", "duration", "message", "detail", "crash", "trace"}
    assert bad["file"] == "tests/test_mod.py" and bad["outcome"] == "failed"
    assert bad["crash"] == {"path": "src/mod/check.py", "line": 2}
    assert {"path": "tests/test_mod.py", "line": 7} in bad["trace"]
    assert "x must be positive" in bad["message"]
    assert rows["tests/test_mod.py::test_ok"]["outcome"] == "passed"
    json.dumps(r)  # plain JSON for the endpoint


def test_collection_error_is_reported(tmp_path):
    proj = _project(tmp_path / "p", {"tests/test_broken.py": "def test_x(:\n    pass\n"})
    r = sandbox.run_project(proj)
    assert r["summary"]["error"] == 1 and not r["ok"]
    assert r["tests"][0]["file"] == "tests/test_broken.py"


def test_an_infinite_loop_fails_that_test_and_the_rest_still_run(tmp_path):
    proj = _project(tmp_path / "p", {"tests/test_loop.py": """\
        def test_spins():
            while True:
                pass

        def test_after():
            assert True
        """})
    r = sandbox.run_project(proj, test_timeout=1)
    rows = {t["id"].split("::")[1]: t for t in r["tests"]}
    assert rows["test_spins"]["outcome"] == "failed" and "Timeout" in rows["test_spins"]["message"]
    assert rows["test_after"]["outcome"] == "passed"


def test_a_run_that_ignores_the_test_timeout_is_killed_and_reported(tmp_path):
    proj = _project(tmp_path / "p", {"tests/test_stubborn.py": """\
        import signal

        def test_stubborn():
            signal.signal(signal.SIGALRM, signal.SIG_IGN)
            while True:
                pass
        """})
    start = time.monotonic()
    r = sandbox.run_project(proj, test_timeout=1)
    assert time.monotonic() - start < 10
    assert r["timed_out"] and not r["ok"]
    assert r["tests"][0]["outcome"] == "timed out" and r["summary"]["timed_out"] == 1


def test_a_forked_sleeper_is_reaped_and_does_not_hold_the_run(tmp_path):
    nap = f"60.{os.getpid()}"  # found by its command line: inside the jail process numbers differ
    proj = _project(tmp_path / "p", {"tests/test_fork.py": f"""\
        import subprocess

        def test_leaves_a_sleeper():
            assert subprocess.Popen(["sleep", "{nap}"]).poll() is not None, "still asleep"
        """})
    start = time.monotonic()
    r = sandbox.run_project(proj, test_timeout=5)
    assert time.monotonic() - start < 10
    assert "still asleep" in r["tests"][0]["message"]
    for _ in range(40):
        if subprocess.run(["pgrep", "-f", f"sleep {nap}"], capture_output=True).returncode:
            break
        time.sleep(0.05)
    else:
        subprocess.run(["pkill", "-9", "-f", f"sleep {nap}"])
        pytest.fail("the sleeper outlived the run")


def test_the_run_sees_no_api_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-not-real")
    proj = _project(tmp_path / "p", {"tests/test_env.py": """\
        import os

        def test_no_keys():
            leaked = [k for k in os.environ if "KEY" in k or "SECRET" in k or "TOKEN" in k]
            assert leaked == []
        """})
    r = sandbox.run_project(proj)
    assert r["ok"], r["tests"]


def test_the_run_cannot_change_the_learners_saved_files(tmp_path):
    proj = _project(tmp_path / "p", {"tests/test_write.py": """\
        from pathlib import Path

        def test_writes_its_own_copy():
            Path("tests/test_write.py").write_text("changed")
        """})
    before = (proj / "tests" / "test_write.py").read_text()
    sandbox.run_project(proj)
    assert (proj / "tests" / "test_write.py").read_text() == before


@pytest.mark.skipif(not sandbox.jail_active(), reason="the filesystem jail (bubblewrap) is Linux only")
def test_jailed_run_cannot_write_outside_its_workdir(tmp_path):
    target = tmp_path / "escaped.txt"
    proj = _project(tmp_path / "p", {"tests/test_escape.py": f"""\
        def test_escape():
            open({str(target)!r}, "w").write("x")
        """})
    r = sandbox.run_project(proj)
    assert not target.exists() and r["summary"]["failed"] == 1


def test_without_a_jail_code_runs_only_if_the_owner_switched_it_off(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "_jail_ok", lambda: False)
    proj = _project(tmp_path / "p", {"tests/test_one.py": "def test_one():\n    assert 1\n"})
    monkeypatch.setattr(sandbox, "_JAIL_MODE", "auto")
    assert "Sandbox unavailable" in sandbox.run_project(proj)["stderr"]
    monkeypatch.setattr(sandbox, "_JAIL_MODE", "off")
    assert sandbox.run_project(proj)["ok"]


@pytest.mark.skipif(not sandbox.jail_active(), reason="no jail here")
def test_the_jail_hides_other_files_and_the_network(tmp_path):
    (tmp_path / "private.txt").write_text("secret")
    assert "secret" not in sandbox.run_python(f"print(open({str(tmp_path / 'private.txt')!r}).read())").stdout
    assert not sandbox.run_python("import socket; socket.create_connection(('1.1.1.1', 443), 2)").ok
    assert sandbox.run_python("open('here.txt', 'w').write('x'); print('fine')").stdout == "fine\n"


def test_deployed_without_a_jail_refuses_to_run(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "_jail_ok", lambda: False)
    monkeypatch.setattr(sandbox, "_JAIL_MODE", "auto")
    monkeypatch.setattr(config, "DEPLOYED", True)
    proj = _project(tmp_path / "p", {"tests/test_one.py": "def test_one():\n    assert 1\n"})
    r = sandbox.run_project(proj)
    assert not r["ok"] and r["tests"] == [] and "Sandbox unavailable" in r["stderr"]


def test_run_python_is_unchanged():
    r = sandbox.run_python("print('hi')")
    assert r.ok and r.stdout == "hi\n"
    r = sandbox.run_python("while True: pass", timeout=1)
    assert not r.ok and r.stderr == "Timed out after 1s."
    r = sandbox.run_python("import sys; print(sys.stdin.read())", stdin="typed")
    assert r.stdout == "typed\n"


def test_one_run_at_a_time_per_learner(home):
    exercises.start_lab(LAB)
    exercises._running.add(str(config.paths().home))
    try:
        with pytest.raises(ExerciseError) as e:
            exercises.run(LAB, "tests")
        assert e.value.status == 429
    finally:
        exercises._running.clear()


def test_run_file_must_be_a_python_file_in_the_exercise(home):
    exercises.start_lab(LAB)
    for bad in ("README.md", "../../x.py", "missing.py"):
        with pytest.raises(ExerciseError):
            exercises.run(LAB, "file", bad)
    assert exercises.run(LAB, "file", "demo.py")["ok"]


# --- endpoints ----------------------------------------------------------------------------

@pytest.fixture
def two_accounts(monkeypatch):
    from eklavya import auth

    root = Path(tempfile.mkdtemp(prefix="eklavya-ex-"))
    monkeypatch.setenv("EKLAVYA_DATA_ROOT", str(root))
    monkeypatch.setenv("EKLAVYA_SECRET_KEY", "test-secret-please-ignore-0123456789abcdef")
    monkeypatch.setenv("EKLAVYA_INSECURE_COOKIES", "1")
    monkeypatch.setattr(config, "DEPLOYED", True)
    auth._fails.clear()
    from eklavya.webapp import create_app

    app = create_app()
    clients = {}
    for name in ("a", "b"):
        auth.create_user(f"{name}@example.com", "passwordlong1")
        c = TestClient(app, follow_redirects=False)
        c.post("/login", data={"email": f"{name}@example.com", "password": "passwordlong1"})
        clients[name] = c
    yield clients
    auth._fails.clear()


def test_account_b_cannot_read_or_write_account_a_exercise(two_accounts):
    a, b = two_accounts["a"], two_accounts["b"]
    assert a.post("/api/ex/start", json={"slug": LAB}).json()["slug"] == LAB
    f = a.get("/api/ex/file", params={"slug": LAB, "path": "src/payments/agent.py"}).json()
    r = a.put("/api/ex/file", json={"slug": LAB, "path": "src/payments/agent.py", "text": "# A's fix\n"},
              headers={"If-Match": str(f["mtime_ns"])})
    assert r.status_code == 200

    # B never started it: nothing to see, nothing to write into
    assert b.get("/api/ex/tree", params={"slug": LAB}).status_code == 404
    assert b.get("/api/ex/file", params={"slug": LAB, "path": "src/payments/agent.py"}).status_code == 404
    assert b.put("/api/ex/file", json={"slug": LAB, "path": "src/payments/agent.py", "text": "x"}).status_code == 404
    # no way to name A's folder
    for slug, path in (("../a", "x.py"), (LAB, "../../../../a/workspace/exercises/" + LAB + "/src/payments/agent.py")):
        assert b.get("/api/ex/file", params={"slug": slug, "path": path}).status_code == 400
    # B's own copy is the untouched starter
    b.post("/api/ex/start", json={"slug": LAB})
    text = b.get("/api/ex/file", params={"slug": LAB, "path": "src/payments/agent.py"}).json()["text"]
    assert "A's fix" not in text and "uuid" in text
    assert a.get("/api/ex/file", params={"slug": LAB, "path": "src/payments/agent.py"}).json()["text"] == "# A's fix\n"


def test_endpoints_tree_conflict_and_catalog(two_accounts):
    a = two_accounts["a"]
    assert {LAB, CACHE_LAB} <= {lab["slug"] for lab in a.get("/api/ex/catalog").json()}
    a.post("/api/ex/start", json={"slug": LAB})
    tree = a.get("/api/ex/tree", params={"slug": LAB}).json()
    assert tree["manifest"]["title"] and any(f["path"] == "README.md" for f in tree["files"])
    body = {"slug": LAB, "path": "src/payments/agent.py", "text": "# one\n"}
    r = a.put("/api/ex/file", json=body, headers={"If-Match": "1"})
    assert r.status_code == 409 and r.json()["mtime_ns"]
    assert a.put("/api/ex/file", json={**body, "path": "README.md"}).status_code == 403
    assert a.get("/api/ex/file", params={"slug": LAB, "path": ".hidden/solution/src/payments/agent.py"}).status_code == 400


def test_deployed_run_endpoint_fails_closed_without_a_jail(two_accounts, monkeypatch):
    monkeypatch.setattr(sandbox, "_jail_ok", lambda: False)
    monkeypatch.setattr(sandbox, "_JAIL_MODE", "auto")
    a = two_accounts["a"]
    a.post("/api/ex/start", json={"slug": LAB})
    r = a.post("/api/ex/run", json={"slug": LAB, "target": "tests"}).json()
    assert not r["ok"] and "Sandbox unavailable" in r["stderr"]


def test_local_run_endpoint_returns_the_structured_report(monkeypatch):
    monkeypatch.setenv("EKLAVYA_HOME", tempfile.mkdtemp(prefix="eklavya-exlocal-"))
    from eklavya.webapp import create_app

    c = TestClient(create_app(), follow_redirects=False)
    c.post("/api/ex/start", json={"slug": LAB})
    r = c.post("/api/ex/run", json={"slug": LAB, "target": "tests"}).json()
    assert r["summary"]["failed"] == 4
    failing = [t for t in r["tests"] if t["outcome"] == "failed"]
    assert all(t["crash"]["path"] and t["crash"]["line"] for t in failing)
    r = c.post("/api/ex/run", json={"slug": LAB, "target": "file", "path": "demo.py"}).json()
    assert r["ok"] and "ch_2" in r["stdout"]
    assert c.post("/api/ex/run", json={"slug": LAB, "target": "shell"}).status_code == 400
