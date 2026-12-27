"""Practise my project: what is copied from a learner's own code, what never is, and a lab around it."""

import io
import json
import os
import tempfile

os.environ.setdefault("EKLAVYA_HOME", tempfile.mkdtemp(prefix="eklavya-pj-"))

import pytest  # noqa: E402

from eklavya import config, exercises, lab_downloads, path, project_code, report, tools  # noqa: E402
from tests.test_lab_downloads import _archive  # noqa: E402

CODE = {"app/price.py": "def total(prices):\n    return sum(prices)\n", "README.md": "# shop\n"}


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("EKLAVYA_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setattr(config, "DEPLOYED", False)
    from eklavya.db import init_db

    init_db()
    return tmp_path


def _project(tmp_path, extra=()):
    root = tmp_path / "shop"
    for rel, text in {**CODE, **dict(extra)}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


@pytest.mark.parametrize("rel", [
    ".env", "app/.env.local", ".git/config", "node_modules/x/index.js", "venv/lib/a.py", "server.pem", "credentials.json",
    "client_secret.json", "id_rsa", "photo.png", "data.sqlite", "../up.py", "/etc/x.py", "config/secrets.yaml"])
def test_keys_libraries_and_data_are_never_copied(rel):
    assert not project_code.wanted(rel, 10)


def test_ordinary_code_is_wanted_up_to_a_size():
    assert project_code.wanted("src/secrets.py", 10) and project_code.wanted("Dockerfile", 10)
    assert not project_code.wanted("src/a.py", project_code.MAX_FILE_BYTES + 1)


def test_a_folder_is_copied_without_secrets_or_links(home):
    root = _project(home, {".env": "KEY=canary", "node_modules/a/b.js": "x"})
    (home / "outside.py").write_text("canary")
    (root / "link.py").symlink_to(home / "outside.py")
    (root / "linked").symlink_to(home)
    out = tools.save_project("Shop!", why="my portfolio", code=str(root))
    assert "2 files are in /workspace/projects/shop/: README.md, app/price.py" in out
    (root / "app/price.py").write_text("changed = 1\n")
    assert (project_code.folder("Shop!") / "app/price.py").read_text() == CODE["app/price.py"]
    assert "code: 2 files in /workspace/projects/shop/" in report.projects_block()


def test_a_failed_refresh_keeps_the_old_copy(home, monkeypatch):
    project_code.bring_in("shop", str(_project(home)))
    monkeypatch.setattr(project_code, "MAX_FILES", 1)
    with pytest.raises(exercises.ExerciseError, match="Choose a smaller folder"):
        project_code.bring_in("shop", str(home / "shop"))
    assert len(project_code.files("shop")) == 2
    assert [p.name for p in project_code.folder("shop").parent.iterdir()] == ["shop"]


def test_places_that_are_not_a_project_are_refused(home, monkeypatch):
    for bad in ("~", "/", "~/.ssh", str(home / "nothing"), str(config.paths().home)):
        with pytest.raises(exercises.ExerciseError):
            project_code.bring_in("x", bad)
    monkeypatch.setattr(config, "DEPLOYED", True)
    with pytest.raises(exercises.ExerciseError, match="cannot see folders"):
        project_code.bring_in("x", str(_project(home)))


def test_a_public_repository(home, monkeypatch):
    asked = []
    monkeypatch.setattr(lab_downloads, "repo_archive", lambda name, ref: asked.append((name, ref)) or io.BytesIO(
        _archive({"shop-1/app/price.py": "x = 1\n", "shop-1/.github/a.yml": "x"}, {"shop-1/app/l.py": "/etc/passwd"})))
    assert project_code.bring_in("shop", "https://github.com/me/shop.git") == ["app/price.py"]
    assert asked == [("me/shop", "HEAD")]
    with pytest.raises(exercises.ExerciseError, match="one repository"):
        project_code.bring_in("shop", "https://github.com/me")


def test_the_page_adds_practises_and_removes(home):
    from fastapi.testclient import TestClient

    from eklavya.webapp import create_app

    web = TestClient(create_app())
    body = {"name": "shop", "files": [{"path": "shop/app/price.py", "text": "x = 1\n"}, {"path": "shop/.env", "text": "KEY=1"}]}
    assert web.post("/api/path/projects/code", json=body).status_code == 404   # not one of their projects
    web.post("/api/path/projects", json={"projects": [{"name": "shop"}]})
    assert web.post("/api/path/projects/code", json=body).json() == {"files": 1}
    shown = web.get("/api/path").json()
    assert shown["projects"][0]["code_files"] == 1 and ".py" in shown["code_rules"]["keep"]
    assert web.post("/api/path/projects/code", json={"name": "shop", "source": "/nowhere"}).status_code == 400
    web.delete("/api/path/projects/code?name=shop")
    assert web.get("/api/path").json()["projects"][0]["code_files"] == 0


def test_a_lab_around_their_own_project_asks_nothing(home):
    project_code.bring_in("shop", str(_project(home)))
    root = exercises.exercise_dir("shop-total")
    root.mkdir(parents=True)
    manifest = {"slug": "shop-total", "title": "The wrong total", "kind": "debug", "entry": "app/app/price.py", "open_files": ["README.md"],
                "protected": ["tests/"], "concepts": ["Lists"], "repos": [{"project": "shop", "folder": "app", "only": ["app"]}]}
    (root / "exercise.json").write_text(json.dumps(manifest))

    def never(_):
        raise AssertionError("asked about the learner's own code")

    out = tools._open_exercise("shop-total", False, never)
    assert out.startswith("Fetched and ready to use. Files: app/app/price.py.") and "not opened" in out
    (root / "app/app/price.py").write_text("def total(prices):\n    return sum(prices[1:])\n")
    for rel, text in {"README.md": "# The wrong total\n", "tests/test_total.py": "from app.price import total\n\n\ndef test_all():\n    assert total([1, 2]) == 3\n",
                      ".hidden/tests_hidden/test_more.py": "from app.price import total\n\n\ndef test_one():\n    assert total([5]) == 5\n",
                      ".hidden/solution/app/app/price.py": CODE["app/price.py"]}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    out = tools._open_exercise("shop-total", False, never)
    assert out.startswith(tools.EXERCISE_MARK), out
    assert (project_code.folder("shop") / "app/price.py").read_text() == CODE["app/price.py"]


def test_a_lab_around_a_project_with_no_code_says_so(home):
    root = exercises.exercise_dir("x-lab")
    root.mkdir(parents=True)
    (root / "exercise.json").write_text(json.dumps({"slug": "x-lab", "repos": [{"project": "gone", "folder": "app"}]}))
    assert "no code of the project gone here" in tools._open_exercise("x-lab", False, lambda d: True)


@pytest.mark.parametrize("mode", ["onboard", "chat"])
def test_the_private_notes_never_show_in_a_chat_or_its_title(home, mode):
    from eklavya import progress
    from eklavya.chatstore import _strip_ctx

    path.save_projects([{"name": "shop", "why": "my portfolio\n\nand more"}, {"name": "bot"}])
    tools.add_goal("short", "finish it")
    tools.schedule_review("closures", "thought they copy")
    progress.ensure_session(30, mode)
    full = report.with_session_context("Let's practise.", mode=mode, first_turn=True)
    assert "their projects" in full and _strip_ctx(full) == "Let's practise."


def test_onboarding_is_told_what_it_would_have_to_look_up(home):
    text = report.with_session_context("hi", mode="onboard")
    assert "no résumé uploaded" in text and "on their own computer" in text
    assert "résumé" not in report.with_session_context("hi", mode="chat", first_turn=True)


def test_a_tutor_in_another_app_reads_the_copy_by_the_projects_name(home):
    project_code.bring_in("shop", str(_project(home)))
    assert tools.read_code("shop") == "README.md\napp/price.py"
    assert "2:     return sum(prices)" in tools.read_code("shop", "app/price.py")
    assert tools.read_code("shop", find="SUM(") == "app/price.py:2: return sum(prices)"
    assert "There is no ../../eklavya.db" in tools.read_code("shop", "../../eklavya.db")
