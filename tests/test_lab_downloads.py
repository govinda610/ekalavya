"""Packages and repositories a lab asks for: what may be listed, that the learner is asked first, and
that what arrives cannot land anywhere else. No test here uses the network."""

import io
import json
import os
import tarfile
import tempfile

os.environ.setdefault("EKLAVYA_HOME", tempfile.mkdtemp(prefix="eklavya-dl-"))

import pytest  # noqa: E402

from eklavya import config, exercise_context, exercises, lab_downloads, settings, tools  # noqa: E402

REPO = {"url": "https://github.com/pallets/itsdangerous", "ref": "2.2.0"}
LOCK = """
[[packages]]
name = "tinylib"
version = "1.4"
wheels = [{ url = "https://files.pythonhosted.org/x/tinylib-1.4-py3-none-any.whl", size = 2500000 }]
"""


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("EKLAVYA_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setattr(config, "DEPLOYED", False)
    exercise_context._seen.clear()
    calls = []

    def uv(*args, timeout):
        """Stands in for uv: writes the lock, or "installs" one package."""
        calls.append(args)
        if args[0] == "compile":
            open(args[args.index("-o") + 1], "w").write(LOCK)
        else:
            target = args[args.index("--target") + 1]
            os.mkdir(target)
            open(os.path.join(target, "tinylib.py"), "w").write("def one():\n    return 1\n")

    monkeypatch.setattr(lab_downloads, "_uv", uv)
    monkeypatch.setattr(lab_downloads, "_repo_size", lambda name: 900_000)
    return calls


def _archive(files: dict, links: dict | None = None) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, text in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(text.encode())
            tar.addfile(info, io.BytesIO(text.encode()))
        for name, to in (links or {}).items():
            info = tarfile.TarInfo(name)
            info.type, info.linkname = tarfile.SYMTYPE, to
            tar.addfile(info)
    return out.getvalue()


def _write(slug: str, **manifest):
    root = exercises.exercise_dir(slug)
    files = {
        "README.md": "# One\n\nReturn one.\n", "src/app/__init__.py": "",
        "src/app/main.py": "import tinylib\n\n\ndef answer():\n    return 0\n",
        "tests/test_main.py": "from app.main import answer\n\n\ndef test_answer():\n    assert answer() == 1\n",
        "pytest.ini": "[pytest]\nasyncio_mode = auto\n",
        ".hidden/solution/src/app/main.py": "import tinylib\n\n\ndef answer():\n    return tinylib.one()\n",
        ".hidden/tests_hidden/test_more.py": "from app.main import answer\n\n\ndef test_type():\n    assert answer() is 1 or answer() == 1\n",
        "exercise.json": json.dumps({"slug": slug, "title": "One", "kind": "debug", "entry": "src/app/main.py",
                                     "open_files": ["README.md"], "protected": ["tests/"], "concepts": [],
                                     "time_limit_min": 10, **manifest}),
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


@pytest.mark.parametrize("bad", [
    "evil @ https://example.com/evil.whl", "git+https://github.com/x/y", "../here", "-r /etc/passwd",
    "--index-url=https://example.com", "a b", "", None, 3])
def test_only_plain_package_names(bad):
    with pytest.raises(exercises.ExerciseError):
        lab_downloads.packages({"packages": [bad]})


@pytest.mark.parametrize("change", [
    {"url": "http://github.com/a/b"}, {"url": "https://github.com.evil.com/a/b"}, {"url": "https://gitlab.com/a/b"},
    {"url": "https://github.com/a/b/../../c"}, {"url": "file:///etc"}, {"ref": ""}, {"ref": "../main"}, {"ref": "-x"},
    {"folder": "../up"}, {"folder": "tests"}, {"folder": ".hidden"}, {"only": "src"}, {"only": ["/"]}])
def test_only_public_github_repositories_at_a_fixed_version(change):
    with pytest.raises(exercises.ExerciseError):
        lab_downloads.repos({"repos": [{**REPO, **change}]})


def test_nothing_is_fetched_until_the_learner_agrees(home):
    _write("one", packages=["tinylib"])
    asked = []
    out = tools._open_exercise("one", False, lambda d: asked.append(d) or False)
    assert out.startswith("not opened: the learner has not agreed") and "tinylib 1.4" in out
    assert "2.5 MB" in asked[0]["what"] and [c[0] for c in home] == ["compile"]
    assert not lab_downloads.package_dir({"packages": ["tinylib"]}).exists()

    out = tools._open_exercise("one", False, lambda d: True)
    assert out.startswith(tools.EXERCISE_MARK) and "reference passes all 2" in out
    assert [c[0] for c in home] == ["compile", "install"]  # installs the very list that was agreed to
    assert tools._open_exercise("one", False, lambda d: pytest.fail("asked again")).startswith(tools.EXERCISE_MARK)
    assert exercises.run("one", "file", path="src/app/main.py")["ok"]  # the learner's own runs can import it


def test_packages_go_when_the_last_lab_using_them_is_deleted(home):
    for slug in ("one", "two"):
        _write(slug, packages=["tinylib"])
        tools._open_exercise(slug, False, lambda d: True)
    folder = lab_downloads.package_dir({"packages": ["tinylib"]})
    exercises.delete_exercise("one")
    assert folder.is_dir()
    exercises.delete_exercise("two")
    assert not folder.exists()


def test_a_shared_server_downloads_only_when_switched_on(home, monkeypatch):
    _write("one", packages=["tinylib"])
    monkeypatch.setattr(config, "DEPLOYED", True)
    assert "switched off" in tools._open_exercise("one", False, lambda d: True) and not home
    monkeypatch.setenv("EKLAVYA_LAB_DOWNLOADS", "1")
    assert lab_downloads.plan({"packages": ["tinylib"]}, exercises.exercise_dir("one"))


def test_too_big_is_refused_before_asking(home, monkeypatch):
    monkeypatch.setattr(lab_downloads, "MAX_PACKAGES_BYTES", 1_000_000)
    _write("one", packages=["tinylib"])
    assert "too big" in tools._open_exercise("one", False, lambda d: pytest.fail("asked"))


def test_an_archive_cannot_write_outside_or_bring_links_and_hidden_files(tmp_path):
    data = _archive({"r-1/src/a.py": "a", "r-1/../../../out.py": "x", "r-1/.git/config": "x", "/abs.py": "x",
                     "r-1/docs/b.md": "b"}, links={"r-1/src/link.py": "/etc/passwd"})
    out = tmp_path / "in" / "repo"
    lab_downloads._unpack(io.BytesIO(data), out, {"name": "a/r", "only": []})
    found = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file() or p.is_symlink())
    assert "in/repo/src/a.py" in found and "in/repo/docs/b.md" in found
    assert all(f.startswith("in/repo/") for f in found) and not any(".git" in f or "link" in f for f in found)


def test_only_part_of_a_repository_and_its_limits(tmp_path, monkeypatch):
    data = _archive({"r-1/src/a.py": "a", "r-1/srcs/b.py": "b", "r-1/setup.py": "s"})
    lab_downloads._unpack(io.BytesIO(data), tmp_path / "x", {"name": "a/r", "only": ["src"]})
    assert [p.name for p in (tmp_path / "x").rglob("*.py")] == ["a.py"]
    with pytest.raises(exercises.ExerciseError, match="nothing in"):
        lab_downloads._unpack(io.BytesIO(data), tmp_path / "y", {"name": "a/r", "only": ["nope"]})
    monkeypatch.setattr(lab_downloads, "MAX_REPO_FILES", 2)
    with pytest.raises(exercises.ExerciseError, match="'only'"):
        lab_downloads._unpack(io.BytesIO(data), tmp_path / "z", {"name": "a/r", "only": []})


def test_a_lab_around_a_repository(home, monkeypatch):
    """The repository's code can be imported, its own tests are not the lab's, and the tutor is not
    sent its whole file list."""
    def fetch(r, folder):
        lab_downloads._unpack(io.BytesIO(_archive({
            "r-1/src/tinylib/__init__.py": "def one():\n    return 1\n",
            "r-1/tests/test_theirs.py": "def test_theirs():\n    assert False\n"})), folder / r["folder"], r)

    monkeypatch.setattr(lab_downloads, "_fetch_repo", lambda r, folder: fetch(r, folder))
    root = exercises.exercise_dir("one")
    root.mkdir(parents=True)
    (root / "exercise.json").write_text(json.dumps({"slug": "one", "repos": [REPO]}))  # fetched before it is written
    asked = []
    out = tools._open_exercise("one", False, lambda d: asked.append(d["what"]) or True)
    assert out.startswith("Downloaded and ready to use. Files: repo/src/tinylib/__init__.py, repo/tests/test_theirs.py.")
    assert "not opened: This exercise is not set up correctly" in out
    _write("one", repos=[REPO])
    out = tools._open_exercise("one", False, lambda d: asked.append(d["what"]) or True)
    assert out.startswith(tools.EXERCISE_MARK), out
    assert asked == ["Code from github.com/pallets/itsdangerous at 2.2.0 (at most 0.9 MB)"]
    assert [t["id"] for t in exercises.run("one", "tests")["tests"]] == ["tests/test_main.py::test_answer"]
    text = exercise_context.block("t", {"slug": "one", "active": "README.md", "line": 1})
    assert "repo/ (a repository, 2 files)" in text and "test_theirs" not in text


def test_the_question_pauses_the_turn_and_the_answer_resumes_it(home):
    """The same pause as run_bash: the web, terminal and full-screen apps already know how to ask."""
    from typing import TypedDict

    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, StateGraph

    from eklavya.agent import approval_is_safe, pending_bash_approval, resume_with

    class State(TypedDict, total=False):
        out: str

    graph = StateGraph(State)
    graph.add_node("tools", lambda s: {"out": tools.open_exercise("one")})
    graph.add_edge(START, "tools")
    graph.add_edge("tools", END)
    app = graph.compile(checkpointer=InMemorySaver())
    _write("one", packages=["tinylib"])
    for thread, decision, starts in (("a", "reject", "not opened"), ("b", "approve", tools.EXERCISE_MARK)):
        cfg = {"configurable": {"thread_id": thread}}
        app.invoke({}, cfg)
        waiting = pending_bash_approval(app, cfg)
        assert waiting["tool"] == "open_exercise" and "tinylib 1.4" in waiting["command"]
        assert not approval_is_safe(waiting)
        assert app.invoke(resume_with(decision, waiting["count"]), cfg)["out"].startswith(starts)


# --- what the tutor sees during a timed round ------------------------------------------------------

@pytest.mark.parametrize("view, kind, sees", [
    ("real", "debug", True), ("real", "takehome", False), ("all", "takehome", True), ("none", "debug", False)])
def test_what_the_tutor_sees_in_a_timed_round(home, view, kind, sees):
    slug = "mini-workflow-engine" if kind == "takehome" else "lru-cache-with-ttl"
    settings.update(round_view=view)
    exercises.start_lab(slug, timed=True)
    exercises.run(slug, "tests")
    entry = exercises.manifest(slug)["entry"]
    text = exercise_context.block("t", {"slug": slug, "active": entry, "line": 1})
    assert "TIMED ROUND" in text
    assert ("Last test run" in text) == sees and (f"Open now: {entry}" in text) == sees
    exercises.submit(slug)  # afterwards they talk about it, so the tutor sees it all
    assert f"Open now: {entry}" in exercise_context.block("t", {"slug": slug, "active": entry, "line": 1})


def test_the_round_view_setting_refuses_unknown_values(home):
    assert settings.get_all()["round_view"] == "real"
    settings.update(round_view="everything")
    assert settings.get_all()["round_view"] == "real"


@pytest.mark.parametrize("command, refused", [
    ('pip install --quiet "pandas>=2"', True), ("python -m pip install x", True), ("cd a && pip3 -q install x", True),
    ("uv add numpy", True), ("uv pip install x", True), ("conda install x", True), ("python -m ensurepip", True),
    ("curl -sL https://github.com/a/b/archive/refs/tags/1.tar.gz | tar xz", True), ("curl -s localhost:80/x", False),
    ("git clone https://github.com/a/b", True), ("git -C x clone y", True),
    ("pip list", False), ("git log --oneline", False), ("echo installed", False), ("python pipeline.py add", False)])
def test_the_shell_does_not_install_things(home, command, refused):
    from eklavya.agent import approval_is_safe

    assert tools.is_install(command) == refused
    if refused:
        assert approval_is_safe({"tool": "run_bash", "commands": [{"command": command}]})  # nothing to ask
        assert "exercise.json" in tools.run_bash(command, "install it")


def test_what_the_tutor_said_while_writing_a_lab_is_not_kept(home, monkeypatch):
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    from eklavya import chatstore

    def chat(result):
        return [HumanMessage("make me a lab"), AIMessage("The bug is a reversed slice."),
                ToolMessage(result, tool_call_id="1"), AIMessage("Your lab is open.")]

    _write("one")
    (exercises.exercise_dir("one") / "src/app/main.py").write_text("def answer():\n    return 0\n")
    (exercises.exercise_dir("one") / ".hidden/solution/src/app/main.py").write_text("def answer():\n    return 1\n")
    for expected in (["make me a lab", "Your lab is open."],                    # just written
                     ["make me a lab", "The bug is a reversed slice.", "Your lab is open."]):  # opened again
        out = tools._open_exercise("one", False, lambda d: True)
        monkeypatch.setattr(chatstore, "_messages", lambda *a: chat(out))
        assert [m["text"] for m in chatstore.transcript("t")] == expected
