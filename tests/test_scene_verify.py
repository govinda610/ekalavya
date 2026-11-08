"""Tests for the scene verifier: pure checks, then golden-good / mutation-broken scenes through real Chrome."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "scene_fixtures"))
from mutations import GOLDEN_DIR, MUTATIONS, build  # noqa: E402

from eklavya import scene_verify as sv  # noqa: E402
from eklavya import scene_verify_checks as ck  # noqa: E402
from eklavya.scene_spec import normalise_scene  # noqa: E402
from eklavya.scene_verify_semantic import semantic_findings  # noqa: E402

MOCK_ENGINE = Path(__file__).parent / "scene_fixtures" / "mock_engine.js"
GOLDENS = sorted(p.stem for p in GOLDEN_DIR.glob("*.json"))


def item(id, x, y, w, h, text=None, **kw):
    return {"id": id, "kind": "text" if text else "shape", "text": text, "box": {"x": x, "y": y, "w": w, "h": h},
            "z": 0, "visible": True, **kw}


def failed(findings, check):
    return [f for f in findings if f.check == check and f.severity == "fail"]


# ---------- pure checks (no browser) ----------
def test_text_text_overlap_fails_and_hint_gives_a_move():
    out = ck.check_overlaps([item("a", 0, 0, 100, 20, "A"), item("b", 50, 0, 100, 20, "B")], "geometry", "desktop", 0)
    assert failed(out, "overlap") and "move" in out[0].hint


def test_annotation_on_target_and_container_are_not_overlaps():
    items = [item("pt", 100, 100, 40, 40), item("note", 100, 100, 60, 20, "x", annotates="pt"),
             item("panel", 0, 0, 400, 300, opaque=True, z=0, contains=["n2"]), item("n2", 10, 10, 50, 20, "y", z=1)]
    assert ck.check_overlaps(items, "g", None, None) == []


def test_bounds_and_behind_camera():
    out = ck.check_bounds([item("a", 590, 10, 100, 20, "A"), item("c", 0, 0, float("nan"), 5, "C")], 640, 360, "g", None, None)
    assert failed(out, "off-viewport") and failed(out, "behind-camera")


def test_contrast_has_no_rounding():
    assert ck.contrast_ratio((0, 0, 0), (255, 255, 255)) == pytest.approx(21.0)
    just_under = ck.check_contrast([{"id": "t", "fg": (118, 118, 118), "bg": (255, 255, 255)}], {}, "g", None, None)
    assert just_under == []  # #767676 is the lightest grey that reaches 4.5:1
    assert ck.check_contrast([{"id": "t", "fg": (119, 119, 119), "bg": (255, 255, 255)}], {}, "g", None, None)


def test_alignment_ignores_mixed_heights_but_flags_3px_offset():
    ok = [item(f"i{n}", 100 * n, 100, 80, 20 + 10 * n, "t") for n in range(3)]
    ok = [dict(i, box=dict(i["box"], y=100 - 5 * n)) for n, i in enumerate(ok)]  # centres aligned
    assert not ck.check_alignment(ok, "g", None, None)
    bad = [item("a", 0, 100, 80, 20, "a"), item("b", 100, 103, 80, 20, "b"), item("c", 200, 100, 80, 20, "c")]
    assert failed(ck.check_alignment(bad, "g", None, None), "alignment")


def test_lint_catches_structure_errors_without_a_browser():
    rep = sv.verify_scene({"objects": []}, engine_script=MOCK_ENGINE, only=[])
    assert rep["verdict"] == "fail" and rep["failed_stages"] == ["lint"]


def test_fail_closed_when_spec_is_not_an_object():
    assert sv.verify_scene(["nope"], engine_script=MOCK_ENGINE, only=[])["verdict"] == "fail"


def test_judge_hooks_fail_closed():
    ok = sv.stage_judge("vlm", lambda p: [{"check": "layout", "verdict": "pass"}], {})
    unsure = sv.stage_judge("vlm", lambda p: [{"check": "layout", "verdict": "unsure", "evidence": "dense"}], {})
    crash = sv.stage_judge("vlm", lambda p: 1 / 0, {})
    skipped = sv.stage_judge("vlm", None, {})
    assert (ok.status, unsure.status, crash.status, skipped.status) == ("pass", "fail", "fail", "skipped")


def test_approval_store_hash_changes_on_edit(tmp_path):
    spec = json.loads((GOLDEN_DIR / "flow_diagram.json").read_text())
    h1 = sv.content_hash(spec, MOCK_ENGINE)
    spec["objects"][0]["text"] = "edited"
    assert sv.content_hash(spec, MOCK_ENGINE) != h1
    store = sv.ApprovalStore(tmp_path / "a.db")
    with pytest.raises(ValueError):
        store.approve(h1, "reviewer")  # never verified
    store.record({"hash": h1, "verdict": "pass", "stages": [{"stage": "lint", "status": "pass"}]})
    assert store.status(h1) == "candidate" and not store.is_approved(h1)
    store.approve(h1, "reviewer")
    assert store.is_approved(h1)
    store.record({"hash": h1, "verdict": "pass", "stages": []})
    assert store.is_approved(h1)  # re-verification never silently drops an approval
    store.record({"hash": "x", "verdict": "fail", "stages": []})
    assert store.status("x") == "quarantined"


# ---------- real browser ----------
EXAMPLES = sorted((Path(__file__).parent.parent / "data" / "scene_examples").glob("*.json"))


def _bars_spec(**over):
    bars = {"id": "b", "type": "bars", "values": [48, 30, 12, 9], "labels": ["South", "East", "North", "West"],
            "unit": "M", "ylabel": "revenue", "axis_kind": "nominal", "sort": "desc"}
    bars.update(over)
    return {"kind": "2d", "title": "t", "objects": [bars], "params": {}, "steps": [], "xlabel": "x", "ylabel": "y"}


def _semantic_checks(spec):
    return {(f.check, f.severity) for f in semantic_findings(spec)}


def test_sorted_nominal_bars_pass_and_unsorted_fail():
    assert _semantic_checks(_bars_spec()) == set()
    assert ("bar-sort", "fail") in _semantic_checks(_bars_spec(values=[12, 48, 9, 30]))


def test_bar_sort_exemptions():
    unsorted = [12, 48, 9, 30]
    assert _semantic_checks(_bars_spec(values=unsorted, axis_kind="temporal")) == set()
    assert _semantic_checks(_bars_spec(values=unsorted, axis_kind="ordinal")) == set()
    assert ("bar-sort-pinned", "warn") in _semantic_checks(_bars_spec(values=unsorted, sort="as_given"))
    # 'Other' last is correct even though it is bigger than the bar before it
    assert _semantic_checks(_bars_spec(values=[40, 10, 30], labels=["A", "B", "Other"], sort="desc")) == set()


def test_months_out_of_calendar_order_fail():
    months = _bars_spec(values=[3, 9, 5], labels=["Feb", "Jan", "Mar"], axis_kind="temporal", sort="as_given")
    assert ("temporal-order", "fail") in _semantic_checks(months)
    assert "temporal-order" not in {c for c, _ in _semantic_checks(_bars_spec(values=[3, 9, 5], labels=["Jan", "Feb", "Mar"], axis_kind="temporal"))}


def test_bar_integrity_and_units():
    assert ("bar-labels-count", "fail") in _semantic_checks(_bars_spec(labels=["a", "b"]))
    assert ("bar-duplicate-label", "fail") in _semantic_checks(_bars_spec(labels=["a", "a", "b", "c"]))
    assert {"bar-no-unit", "bar-no-ylabel"} <= {c for c, _ in _semantic_checks(_bars_spec(unit="", ylabel=""))}


def test_typo_identifier_that_became_a_slider_is_flagged():
    auto = {"min": 0.0, "max": 3.0, "value": 1.0, "step": 0.05}
    spec = _bars_spec()
    spec["params"] = {"am": {**auto, "label": "am"}, "a": {**auto, "label": "a"}, "k": {"min": 0, "max": 5, "value": 2, "step": 1, "label": "gain"}}
    found = _semantic_checks(spec)
    assert ("inferred-slider", "fail") in found and ("inferred-slider-undeclared", "warn") in found
    assert not any(c.startswith("inferred") and "k" in c for c, _ in found)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_normalised_examples_pass_the_static_stages(path):
    spec, _ = normalise_scene(json.loads(path.read_text()))
    rep = sv.verify_scene(spec, only=[])
    static = [f for s in rep["stages"] if s["stage"] in ("lint", "math", "semantic") for f in s["findings"] if f["severity"] == "fail"]
    assert not static, static


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    pw = sync_api.sync_playwright().start()
    try:
        b = pw.chromium.launch(channel="chrome", headless=True, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    except Exception as e:  # noqa: BLE001
        pw.stop()
        pytest.skip(f"Chrome not available: {e}")
    yield b
    b.close()
    pw.stop()


@pytest.mark.parametrize("name", GOLDENS)
def test_golden_scene_passes_every_deterministic_stage(browser, name):
    spec = json.loads((GOLDEN_DIR / f"{name}.json").read_text())
    rep = sv.verify_scene(spec, engine_script=MOCK_ENGINE, browser=browser)
    assert rep["verdict"] == "pass", "\n".join(rep["repair_hints"])


def test_report_has_filmstrip_and_repair_hints(browser, tmp_path):
    spec, _, _ = build("overlapping-labels")
    rep = sv.verify_scene(spec, engine_script=MOCK_ENGINE, browser=browser, only=["geometry"], out_dir=tmp_path)
    assert rep["verdict"] == "fail" and rep["repair_hints"][0].startswith("1. [geometry/overlap]")
    assert (tmp_path / "filmstrip_phone.png").stat().st_size > 1000
    assert json.loads((tmp_path / "report.json").read_text())["hash"] == rep["hash"]


RESULTS: dict[str, tuple[bool, int, int]] = {}


@pytest.mark.parametrize("name", [m[0] for m in MUTATIONS])
def test_mutation_is_caught_by_the_intended_check(browser, name):
    spec, stage, check = build(name)
    rep = sv.verify_scene(spec, engine_script=MOCK_ENGINE, browser=browser, only=[stage] if stage not in ("lint", "math") else [])
    fails = [f for s in rep["stages"] for f in s["findings"] if f["severity"] == "fail"]
    intended = [f for f in fails if f["stage"] == stage and f["check"] == check]
    RESULTS[name] = (bool(intended), len(intended), len(fails))
    assert intended, f"{name}: expected {stage}/{check}, got {[(f['stage'], f['check']) for f in fails]}"
    assert rep["verdict"] == "fail"


def test_catch_rate_summary():
    if len(RESULTS) < len(MUTATIONS):
        pytest.skip("mutation tests did not all run")
    caught = sum(1 for ok, _, _ in RESULTS.values() if ok)
    intended = sum(n for _, n, _ in RESULTS.values())
    total = sum(t for _, _, t in RESULTS.values())
    print(f"\nrecall {caught}/{len(RESULTS)}; attribution precision {intended}/{total} fail findings carry the intended check")
    assert caught / len(RESULTS) >= 0.95


def test_caption_claims_are_checked_against_the_data():
    spec = _bars_spec(values=[48, 30, 12], labels=["South", "East", "North"])
    spec["steps"] = [{"caption": "South leads."}, {"caption": "North is the lowest."}]
    assert "claim-vs-data" not in {c for c, _ in _semantic_checks(spec)}
    spec["steps"] = [{"caption": "East is the highest."}]
    assert ("claim-vs-data", "fail") in _semantic_checks(spec)
    spec["steps"] = [{"caption": "East is the smallest region."}]
    assert ("claim-vs-data", "fail") in _semantic_checks(spec)


def test_numbers_typed_into_captions_need_a_source():
    spec = _bars_spec(values=[48, 30, 12], labels=["South", "East", "North"])
    spec["steps"] = [{"caption": "South is 53% of the 90 total."}]   # 48/90 = 53%
    assert "unsourced-number" not in {c for c, _ in _semantic_checks(spec)}
    spec["steps"] = [{"caption": "South grew 73% last year."}]
    assert ("unsourced-number", "warn") in _semantic_checks(spec)


def test_bar_scale_warnings():
    assert ("bar-dynamic-range", "warn") in _semantic_checks(_bars_spec(values=[5000, 30, 12, 9], labels=list("abcd")))
    assert ("bar-negative", "warn") in _semantic_checks(_bars_spec(values=[30, 12, -4], labels=list("abc")))


def _real_engine_fail_checks(browser, raw: dict) -> set[str]:
    from eklavya.scene_spec import normalise_scene
    spec, _ = normalise_scene(raw)
    rep = sv.verify_scene(spec, browser=browser, only=["geometry"])
    return {f["check"] for s in rep["stages"] for f in s["findings"] if f["severity"] == "fail"}


def test_real_engine_flags_a_tiny_figure_in_a_big_stage(browser):
    """A 2x2 table or a one-line code block is a small figure floating in a large stage; a two-bar chart fills it."""
    tiny_table = {"title": "t", "objects": [{"type": "table", "id": "t", "rows": [[1, 2], [3, 4]]}], "steps": [{"caption": "A tiny table."}]}
    one_line = {"title": "t", "objects": [{"type": "code", "id": "c", "lines": ["x = 1"]}], "steps": [{"caption": "One line."}]}
    two_bars = {"title": "t", "objects": [{"type": "bars", "id": "b", "values": [2, 1], "labels": ["a", "b"], "unit": "M", "ylabel": "v"}],
                "steps": [{"caption": "Two bars."}]}
    assert "empty-space" in _real_engine_fail_checks(browser, tiny_table)
    assert "empty-space" in _real_engine_fail_checks(browser, one_line)
    assert "empty-space" not in _real_engine_fail_checks(browser, two_bars)


def test_3d_fill_accepts_a_height_limited_figure_but_not_a_tiny_one():
    def item(id_, kind, x0, y0, x1, y1):
        return {"id": id_, "kind": kind, "visible": True, "box": {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}}
    height_limited = [item("v", "arrows3d", 300, 20, 630, 500)]                      # 35% by area, 93% of the height
    tiny_with_axes = [item("v", "arrows3d", 400, 200, 520, 320), item("axis_x", "axis", 380, 330, 400, 350),
                      item("axis_z", "axis", 450, 180, 470, 200)]                      # union 140x170 of 930x515
    assert not ck.check_fill(height_limited, 930, 515, "geometry", "desktop", 8.0, is_3d=True)
    assert ck.check_fill(height_limited, 930, 515, "geometry", "desktop", 8.0, is_3d=False)
    assert ck.check_fill(tiny_with_axes, 930, 515, "geometry", "desktop", 8.0, is_3d=True)


def _frame_pair(browser, edit_js: str):
    """Frames of row_of_three before and after running `edit_js` on its page, and whether they compare equal (decided while the page is open)."""
    spec = json.loads((GOLDEN_DIR / "row_of_three.json").read_text())
    with sv.SceneServer(spec, MOCK_ENGINE) as server:
        s = sv.Session(browser, server, sv.VIEWPORTS["desktop"], "desktop")
        s.analyzer = None
        try:
            before = s.at(0) and s.hash()
            s.page.evaluate(edit_js)
            after = s.hash()
            return before, after, before == after
        finally:
            s.close()


def _overlay(pixels: int, level: int) -> str:
    """A square of `pixels` x 1 shifted `level` grey levels over the stage, outside the stage markup, so the DOM state stays equal."""
    return (f"() => {{ const d = document.createElement('div'); const r = document.querySelector('[data-ek-scene]').getBoundingClientRect();"
            f"d.style.cssText = `position:fixed;left:${{r.left + 40}}px;top:${{r.top + 40}}px;width:{pixels}px;height:1px;background:rgba(255,255,255,{level / 255})`; document.body.appendChild(d); }}")


def test_raster_noise_with_identical_dom_is_the_same_frame(browser):
    before, after, same = _frame_pair(browser, _overlay(9, 12))
    assert before.png != after.png and before.dom == after.dom
    assert same


def test_a_few_strongly_different_pixels_are_still_noise_but_many_are_not(browser):
    assert _frame_pair(browser, _overlay(9, 120))[2]
    assert not _frame_pair(browser, _overlay(sv.NOISE_MAX_PIXELS + 40, 120))[2]


@pytest.mark.parametrize("edit", [
    "document.querySelector('[data-ek-id]').style.transform = 'translateX(3px)'",   # a 3px move
    "document.querySelector('[data-ek-id]').style.background = '#ff0000'",          # a colour change on one object
    "document.querySelector('[data-ek-id]').textContent += 'x'",                     # a one-character text change
], ids=["move-3px", "recolour", "one-char-label"])
def test_real_changes_are_never_excused_as_noise(browser, edit):
    assert not _frame_pair(browser, f"() => {{ {edit}; }}")[2]
