"""Canvas artifacts store — CRUD, pin, filter/search (offline)."""

import os
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="eklavya-art-")
os.environ["EKLAVYA_HOME"] = _TMP
os.environ["EKLAVYA_PROFILE"] = str(Path(_TMP) / "profile.md")

import pytest  # noqa: E402

from eklavya import artifacts  # noqa: E402
from eklavya.db import init_db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    import shutil

    from eklavya import config as _cfg
    db = _cfg.DB_PATH
    if db.exists():
        db.unlink()
    # Clear the file-based artifacts drop-folder too, so file-import tests are isolated.
    art_root = _cfg.paths().workspace / "artifacts"
    if art_root.exists():
        shutil.rmtree(art_root)
    init_db()
    yield


def test_create_and_get():
    a = artifacts.create("Recursion, illustrated", "markdown", "# base case\n")
    assert a["id"] > 0
    assert a["title"] == "Recursion, illustrated"
    assert a["kind"] == "markdown"
    assert a["pinned"] is False
    got = artifacts.get(a["id"])
    assert got["content"] == "# base case\n"


def test_get_missing_returns_none():
    assert artifacts.get(9999) is None


def test_kind_is_normalised():
    a = artifacts.create("x", "CODE", "print(1)")
    assert a["kind"] == "code"
    b = artifacts.create("y", "nonsense", "z")
    assert b["kind"] == "markdown"  # unknown → markdown


def test_list_orders_pinned_then_newest():
    a = artifacts.create("first", "markdown", "a")
    b = artifacts.create("second", "code", "b")
    artifacts.pin(a["id"], True)
    ids = [x["id"] for x in artifacts.list_artifacts()]
    assert ids[0] == a["id"]  # pinned floats to the top
    assert b["id"] in ids


def test_list_filter_by_kind():
    artifacts.create("lesson", "markdown", "m")
    c = artifacts.create("snippet", "code", "print(1)")
    only_code = artifacts.list_artifacts(kind="code")
    assert [x["id"] for x in only_code] == [c["id"]]


def test_list_search_title_and_content():
    artifacts.create("Big-O felt", "viz", "complexity chart")
    artifacts.create("Two pointers", "markdown", "converge and chase")
    hits = artifacts.list_artifacts(query="converge")
    assert len(hits) == 1
    assert hits[0]["title"] == "Two pointers"
    hits2 = artifacts.list_artifacts(query="Big-O")
    assert len(hits2) == 1


def test_update_patches_only_given_fields():
    a = artifacts.create("t", "markdown", "old")
    updated = artifacts.update(a["id"], content="new")
    assert updated["content"] == "new"
    assert updated["title"] == "t"  # untouched
    assert updated["updated_at"] >= a["updated_at"]


def test_update_missing_returns_none():
    assert artifacts.update(9999, title="x") is None


def test_pin_toggles():
    a = artifacts.create("t", "markdown", "x")
    assert artifacts.pin(a["id"], True)["pinned"] is True
    assert artifacts.pin(a["id"], False)["pinned"] is False


def test_delete():
    a = artifacts.create("t", "markdown", "x")
    assert artifacts.delete(a["id"]) is True
    assert artifacts.get(a["id"]) is None
    assert artifacts.delete(a["id"]) is False  # already gone


def test_save_artifact_tool_is_gone():
    # The explicit save tool is replaced by automatic, file-based persistence.
    from eklavya import tools

    assert not hasattr(tools, "save_artifact")
    assert not any(getattr(t, "__name__", "") == "save_artifact" for t in tools.AGENT_TOOLS)


def _artifacts_root():
    from eklavya import config

    root = config.paths().workspace / "artifacts"
    root.mkdir(parents=True, exist_ok=True)
    return root


def test_import_bridge_imports_file_with_title_kind_pillar():
    from eklavya import artifact_import

    root = _artifacts_root()
    (root / "python-fundamentals").mkdir(parents=True, exist_ok=True)
    (root / "python-fundamentals" / "copy-vs-deepcopy.html").write_text(
        "<!doctype html><html><head><title>Copy vs Deepcopy</title></head>"
        "<body><h1>hi</h1></body></html>", encoding="utf-8")

    n = artifact_import.import_new()
    assert n == 1
    rows = artifacts.list_artifacts()
    a = next(r for r in rows if r["rel_path"] == "artifacts/python-fundamentals/copy-vs-deepcopy.html")
    assert a["title"] == "Copy vs Deepcopy"          # from <title>
    assert a["kind"] == "html"                        # from extension
    assert a["pillar"] == "Python Fundamentals"       # from folder slug


def test_import_bridge_dedupes_unchanged_and_updates_changed():
    from eklavya import artifact_import

    root = _artifacts_root()
    f = root / "note.md"
    f.write_text("# First heading\nbody", encoding="utf-8")

    assert artifact_import.import_new() == 1       # imported
    assert artifact_import.import_new() == 0       # unchanged → skipped (no duplicate)
    rows = artifacts.list_artifacts(query="First heading")
    assert len(rows) == 1
    a = rows[0]
    assert a["title"] == "First heading"           # markdown first heading
    assert a["kind"] == "markdown"
    assert a["pillar"] is None                     # dropped at the root → no pillar

    f.write_text("# Second heading\nnew body", encoding="utf-8")
    assert artifact_import.import_new() == 1        # changed → updated (still one row)
    same = artifacts.get(a["id"])
    assert same["title"] == "Second heading"
    assert same["content"] == "# Second heading\nnew body"


def test_import_bridge_title_from_filename_for_code():
    from eklavya import artifact_import

    root = _artifacts_root()
    (root / "two_sum_solution.py").write_text("def two_sum(): pass\n", encoding="utf-8")
    artifact_import.import_new()
    rows = artifacts.list_artifacts(kind="code")
    a = next(r for r in rows if r["rel_path"] == "artifacts/two_sum_solution.py")
    assert a["title"] == "Two Sum Solution"        # prettified filename
    assert a["kind"] == "code"


# --- scene auto-save, dimension, sort ---------------------------------------------------

_EXAMPLES = Path(__file__).resolve().parents[1] / "data" / "scene_examples"


def _fence(name: str) -> str:
    return "Here you go:\n```scene\n" + (_EXAMPLES / name).read_text(encoding="utf-8") + "\n```\nDone."


def test_save_scenes_dedupes_and_derives_dimension():
    from eklavya import artifact_import

    reply = _fence("07_bubble_sort.json") + "\n" + _fence("08_loss_landscape.json")
    assert artifact_import.save_scenes(reply, "t1") == 2
    assert artifact_import.save_scenes(reply, "t1") == 0          # replay: no duplicates
    assert artifact_import.save_scenes(_fence("07_bubble_sort.json"), "t2") == 0
    scenes = artifacts.list_artifacts(kind="scene")
    assert len(scenes) == 2
    by_dim = {a["dimension"]: a for a in scenes}
    assert set(by_dim) == {"2D", "3D"}
    assert by_dim["2D"]["thread_id"] == "t1"
    assert [a["dimension"] for a in artifacts.list_artifacts(kind="scene", dimension="3D")] == ["3D"]
    assert artifacts.create("x", "markdown", "y")["dimension"] is None


def test_save_scenes_ignores_invalid_fence():
    from eklavya import artifact_import

    assert artifact_import.save_scenes("```scene\n{not json\n```") == 0
    assert artifacts.list_artifacts(kind="scene") == []


def test_sort_orders_keep_pinned_first():
    artifacts.create("Banana", "markdown", "x")
    artifacts.create("apple", "markdown", "x")
    c = artifacts.create("Cherry", "markdown", "x")
    artifacts.pin(c["id"])
    titles = lambda s: [x["title"] for x in artifacts.list_artifacts(sort=s)]  # noqa: E731
    assert titles("title") == ["Cherry", "apple", "Banana"]
    assert titles("oldest")[0] == "Cherry" and titles("oldest")[1:] == ["Banana", "apple"]
    assert titles("newest")[0] == "Cherry" and titles("newest")[1:] == ["apple", "Banana"]


def test_list_api_returns_dimension_and_sort():
    from fastapi.testclient import TestClient

    from eklavya import artifact_import
    from eklavya.webapp import create_app

    artifact_import.save_scenes(_fence("07_bubble_sort.json") + _fence("08_loss_landscape.json"))
    client = TestClient(create_app())
    rows = client.get("/api/artifacts?kind=scene&sort=title").json()
    assert all("dimension" in r for r in rows) and len(rows) == 2
    only3d = client.get("/api/artifacts?kind=scene&dimension=3D").json()
    assert [r["dimension"] for r in only3d] == ["3D"]


def test_revised_scene_gets_a_distinct_title():
    import json as _json
    from eklavya import artifact_import

    spec = _json.loads((_EXAMPLES / "07_bubble_sort.json").read_text(encoding="utf-8"))
    revised = _json.loads(_json.dumps(spec))
    revised["array"] = [9, 3, 7, 1]            # a changed version of the same titled scene
    first = "```scene\n" + _json.dumps(spec) + "\n```"
    second = "```scene\n" + _json.dumps(revised) + "\n```"
    assert artifact_import.save_scenes(first, "t1") == 1
    assert artifact_import.save_scenes(second, "t1") == 1
    titles = sorted(a["title"] for a in artifacts.list_artifacts(kind="scene"))
    assert len(titles) == 2 and len(set(titles)) == 2
    assert titles[1].endswith("(revision 2)")


def test_saved_scene_lookup_finds_the_library_copy():
    from fastapi.testclient import TestClient

    from eklavya import artifact_import
    from eklavya.webapp import create_app

    raw = (_EXAMPLES / "08_loss_landscape.json").read_text(encoding="utf-8")
    client = TestClient(create_app())
    assert client.post("/api/scenes/saved", content=raw).json() == {"id": None}    # not saved yet
    artifact_import.save_scenes("```scene\n" + raw + "\n```", "t1")
    saved = artifacts.list_artifacts(kind="scene")[0]
    assert client.post("/api/scenes/saved", content=raw).json() == {"id": saved["id"]}
    assert client.post("/api/scenes/saved", content="{not json").json() == {"id": None}


def test_saved_scene_lookup_survives_a_normaliser_change():
    # A scene saved by an older normaliser hashes differently today; the chat it came from still finds it.
    import json as _json
    from eklavya import artifact_import

    raw = (_EXAMPLES / "07_bubble_sort.json").read_text(encoding="utf-8")
    title = _json.loads(raw)["title"]
    old = artifacts.create(title, "scene", raw, thread_id="t1", content_hash="older-normaliser")
    assert artifact_import.saved_scene_id(raw, "t1") == old["id"]
    assert artifact_import.saved_scene_id(raw, "another-chat") is None
    assert artifact_import.saved_scene_id(raw) is None


def test_html_title_entities_are_decoded():
    from eklavya.artifact_import import _title_from

    assert _title_from("<title>Negation &amp; MI</title>", "html", "x.html") == "Negation & MI"
    assert _title_from("<h1>A &lt; B</h1>", "html", "x.html") == "A < B"


def test_imported_artifacts_are_capped_at_2mb():
    from starlette.testclient import TestClient

    from eklavya.webapp import create_app

    c = TestClient(create_app())
    assert c.post("/api/artifacts", json={"title": "Mine", "kind": "html", "content": "<h1>x</h1>"}).status_code == 200
    assert c.post("/api/artifacts", json={"title": "Big", "kind": "html", "content": "x" * 2_000_001}).status_code == 413
