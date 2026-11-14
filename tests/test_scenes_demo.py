"""The scene-engine demo bundle builds offline: pre-normalised specs, no API calls, no external URLs."""

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_scenes_demo", ROOT / "scripts" / "build_scenes_demo.py")
build_scenes_demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_scenes_demo)

IDS = ["17_merge_sort", "05_attention", "08_loss_landscape", "12_surface_slider"]


def test_bundle_is_static_and_self_contained(tmp_path):
    build_scenes_demo.build(tmp_path)
    for sid in IDS:
        text = (tmp_path / "data" / f"{sid}.json").read_text()
        assert json.loads(text)["kind"] in ("2d", "3d")
        assert "/api/" not in text
        assert len(list((tmp_path / "posters").glob("*.png"))) == 4
    index = (tmp_path / "index.html").read_text()
    assert not re.search(r"https?://", index)
    for name in ("demo.js", "demo.css", "README.txt", "scenes/engine.js", "scenes/vendor/manim-web.browser.js", "katex/katex.min.js"):
        assert (tmp_path / name).is_file()
    assert not (tmp_path / "scenes" / "export.js").exists()
    assert not re.search(r"https?://", (tmp_path / "demo.js").read_text() + (tmp_path / "demo.css").read_text())
