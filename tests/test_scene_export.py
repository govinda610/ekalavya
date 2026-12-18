"""Scene video export: input limits and the job API run offline; real renders need Chrome and ffmpeg."""

import json
import shutil
import time
from pathlib import Path

import pytest

from eklavya import scene_export
from eklavya.scene_export import ExportError

EXAMPLES = Path(__file__).resolve().parent.parent / "data" / "scene_examples"
SIMPLE = json.dumps({"template": "function_explorer", "expr": "a*sin(b*x)"})


def test_plan_counts_frames_and_end_hold():
    seeked, held = scene_export.plan(2.0, 30)
    assert seeked == 61 and held == 30
    assert scene_export.plan(0, 30) == (1, 89)      # no timeline: a 3 second still


def test_limits_reject_bad_options():
    with pytest.raises(ExportError, match="height"):
        scene_export.check_options(5, 30, 999)
    with pytest.raises(ExportError, match="fps"):
        scene_export.check_options(5, 120, 720)
    with pytest.raises(ExportError, match="too long"):
        scene_export.check_options(500, 30, 720)
    scene_export.check_options(60, 30, 1080)


def test_invalid_spec_is_refused_before_any_browser_starts():
    with pytest.raises(ExportError, match="invalid scene"):
        scene_export.start_job("not json at all")
    with pytest.raises(ExportError, match="format"):
        scene_export.start_job(SIMPLE, fmt="gif")


def test_unknown_job_has_no_status_or_file():
    assert scene_export.job_status("nope") is None
    assert scene_export.job_file("nope") is None


def test_api_validates_and_hides_unknown_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv("EKLAVYA_HOME", str(tmp_path))
    monkeypatch.delenv("EKLAVYA_DATA_ROOT", raising=False)
    from starlette.testclient import TestClient
    from eklavya.webapp import create_app

    client = TestClient(create_app())
    assert client.post("/api/scenes/export", content="{").status_code == 400
    assert client.post("/api/scenes/export?height=5", content=SIMPLE).status_code == 400
    assert client.get("/api/scenes/export/nope").status_code == 404
    assert client.get("/api/scenes/export/nope/file").status_code == 404


def test_only_one_export_runs_at_a_time(monkeypatch):
    def slow_render(*args, **kwargs):
        time.sleep(0.5)
        return {}

    monkeypatch.setattr(scene_export, "render", slow_render)
    first = scene_export.start_job(SIMPLE)
    with pytest.raises(ExportError, match="busy"):
        scene_export.start_job(SIMPLE)
    for _ in range(40):
        if scene_export.job_status(first)["state"] != "running":
            break
        time.sleep(0.1)
    assert scene_export.job_status(first)["state"] == "done"


needs_tools = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg not installed")


@needs_tools
@pytest.mark.parametrize("name", ["09_parabola_steps", "11_vectors_3d", "12_surface_slider", "06_bfs", "03_distribution"])
def test_example_exports_to_a_valid_moving_video(name, tmp_path):
    pytest.importorskip("playwright.sync_api")
    out = tmp_path / "scene.mp4"
    try:
        report = scene_export.export_spec((EXAMPLES / f"{name}.json").read_text(), out, fps=10, height=720)
    except ExportError as e:
        if "Chrome is needed" in str(e):
            pytest.skip("chrome not available")
        raise
    assert report["codec"] == "h264" and (report["width"], report["height"]) == (1280, 720)
    assert out.stat().st_size > 1000


@needs_tools
def test_webm_fallback(tmp_path):
    pytest.importorskip("playwright.sync_api")
    out = tmp_path / "scene.webm"
    try:
        report = scene_export.export_spec(SIMPLE, out, fps=10, height=720, fmt="webm")
    except ExportError as e:
        if "Chrome is needed" in str(e) or "no VP9" in str(e):
            pytest.skip(str(e))
        raise
    assert report["codec"] == "vp9"


def test_3d_card_with_formula_fits_the_frame_so_the_caption_is_visible():
    sync_api = pytest.importorskip("playwright.sync_api")
    from eklavya.scene_verify import ENGINE_DIR, SceneServer

    from eklavya import scene_spec

    spec, _warnings, errors = scene_spec.validate_scene((EXAMPLES / "08_loss_landscape.json").read_text())
    assert not errors
    with SceneServer(spec, ENGINE_DIR / "engine.js") as server, sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True, args=scene_export.CHROME_ARGS)
        except Exception:  # noqa: BLE001
            pytest.skip("chrome not available")
        try:
            page = browser.new_page(viewport={"width": scene_export.LAYOUT[0], "height": scene_export.LAYOUT[1]})
            page.add_init_script("localStorage.setItem('ek_story_seen','1')")  # skip the first-visit story cutscene
            page.goto(server.url)
            page.wait_for_function("window.__ready === true", timeout=30000)
            page.add_style_tag(content=scene_export.VIDEO_CSS)
            duration = float(page.evaluate("window.__player.duration") or 0)
            page.evaluate(scene_export.FIT_JS, duration)
            for t in (0, duration / 2, duration):
                page.evaluate("async (t) => { await window.__player.seek(t); await new Promise((r) => setTimeout(r, 100)); }", t)
                assert page.evaluate("document.getElementById('ek').scrollHeight") <= scene_export.LAYOUT[1]
                assert page.evaluate("document.querySelector('#ek .ek-caption').getBoundingClientRect().bottom") <= scene_export.LAYOUT[1]
        finally:
            browser.close()
