"""Mutation-generated broken scenes: each takes a golden spec and breaks exactly one thing.

MUTATIONS rows: (name, golden, mutate(spec), stage that must catch it, check id that must fire).
"""

import copy
import json
from pathlib import Path

GOLDEN_DIR = Path(__file__).parent / "golden"


def load_golden(name: str) -> dict:
    return json.loads((GOLDEN_DIR / f"{name}.json").read_text())


def _obj(spec: dict, oid: str) -> dict:
    return next(o for o in spec["objects"] if o["id"] == oid)


def _debug(**flags):
    def apply(spec):
        spec.setdefault("debug", {}).update(flags)
    return apply


def _set(oid, **props):
    def apply(spec):
        _obj(spec, oid).update(props)
    return apply


def _bind_removed(spec):
    for o in spec["objects"]:
        o.pop("bind", None)


def _ghost_step(spec):
    spec["steps"][1]["show"] = ["ghost_object"]


def _noop_step(spec):
    _obj(spec, "s3")["showFrom"] = 99


def _param_label_removed(spec):
    spec.setdefault("debug", {})["noControlLabel"] = True


def _fast_steps(spec):
    spec["steps"] = [{"t": 0, "narration": "a"}, {"t": 0.05, "narration": "b"}, {"t": 4, "narration": "c"}]


def _frozen(spec):
    spec["duration"] = 0
    _obj(spec, "pulse").pop("track")


def _tiny_stage_content(spec):
    # same objects on a much bigger stage: the drawing is left floating in empty space
    spec["width"], spec["height"] = spec["width"] * 2, spec["height"] * 2


def _overlapping_ticks(spec):
    for oid, x in (("tick_a", 150), ("tick_b", 156)):
        spec["objects"].append({"id": oid, "kind": "tick", "text": "0.5", "x": x, "y": 120, "w": 30, "h": 16, "z": 2})


def _clipped_code(spec):
    _obj(spec, "tA")["text"] = "a[j] > a[j+1] swap them now"
    spec.setdefault("debug", {})["clipText"] = "tA"


def _duplicate_id(spec):
    spec["objects"][1]["id"] = spec["objects"][0]["id"]


def _external_url(spec):
    _obj(spec, "title")["text"] = "see https://evil.example.com/x"


def _wrong_math(spec):
    _obj(spec, "curve")["expr"] = "a*cos(x)"


def _unknown_ident(spec):
    _obj(spec, "curve")["expr"] = "a*sin(x)+fetch"


MUTATIONS = [
    ("overlapping-labels", "flow_diagram", _set("lw", x=85, y=150), "geometry", "overlap"),
    ("offscreen-object", "flow_diagram", _set("Bx", x=600), "geometry", "off-viewport"),
    ("tiny-font", "dense_grid", _set("c2", fontSize=9), "geometry", "min-font"),
    ("low-contrast", "flow_diagram", _set("title", color="#2a3138"), "geometry", "contrast"),
    ("text-behind-shape", "flow_diagram", _set("tA", z=0), "geometry", "text-hidden-behind-shape"),
    ("label-on-wrong-object", "flow_diagram", _set("lw", x=450, y=215, w=80), "geometry", "label-proximity"),
    ("misaligned-row", "row_of_three", _set("r2", y=112), "geometry", "alignment"),
    ("uneven-spacing", "row_of_three", _set("r2", x=285), "geometry", "spacing"),
    ("broken-symmetry", "symmetric_balance", _set("R", x=470), "geometry", "symmetry"),
    ("text-overflows-box", "flow_diagram", _set("tA", text="Input text far too long for box"), "geometry", "text-fit"),
    ("3d-object-behind-camera", "three_d", _set("ball", z3=9), "geometry", "behind-camera"),
    ("clipped-text", "flow_diagram", _clipped_code, "geometry", "clipped-text"),
    ("empty-space", "flow_diagram", _tiny_stage_content, "geometry", "empty-space"),
    ("frustum-cut", "three_d", _set("cube", x3=-3.4), "geometry", "frustum-cut"),
    ("overlapping-tick-labels", "three_d", _overlapping_ticks, "geometry", "overlap"),
    ("mobile-only-offscreen", "flow_diagram", _set("Bx", fixed=True, x=520), "geometry", "off-viewport"),
    ("dead-slider", "slider_dot", _bind_removed, "fuzz", "dead-slider"),
    ("console-error-in-handler", "slider_dot", _debug(throwOnParam=True), "fuzz", "console-error"),
    ("broken-previous-button", "step_timeline", _debug(brokenPrev=True), "fuzz", "step-back-mismatch"),
    ("dead-orbit", "three_d", _debug(deadOrbit=True), "fuzz", "dead-orbit"),
    ("frozen-scene", "flow_diagram", _frozen, "motion", "frozen-scene"),
    ("no-autoplay", "flow_diagram", _debug(noAutoplay=True), "motion", "no-autoplay"),
    ("mount-throws", "flow_diagram", _debug(throwOnLoad=True), "load", "mount-error"),
    ("external-request", "flow_diagram", _debug(fetchExternal=True), "load", "console-error"),
    ("missing-step-target", "step_timeline", _ghost_step, "lint", "missing-step-target"),
    ("duplicate-object-id", "flow_diagram", _duplicate_id, "lint", "duplicate-id"),
    ("external-url-in-spec", "flow_diagram", _external_url, "lint", "forbidden-content"),
    ("wrong-expected-math", "slider_dot", _wrong_math, "math", "expr-mismatch"),
    ("unknown-identifier-in-expr", "slider_dot", _unknown_ident, "math", "expr-invalid"),
    ("noop-step", "step_timeline", _noop_step, "timeline", "noop-step"),
    ("flickering-object", "step_timeline", _set("s1", flicker=0.05), "timeline", "flicker"),
    ("steps-too-fast", "step_timeline", _fast_steps, "timeline", "step-too-fast"),
    ("unlabelled-slider", "slider_dot", _param_label_removed, "a11y", "control-name"),
    ("static-live-region", "step_timeline", _debug(staticLive=True), "a11y", "live-region-static"),
    ("tiny-tap-targets", "step_timeline", _debug(tinyControls=True), "a11y", "target-size"),
    ("no-focus-ring", "slider_dot", _debug(noFocusRing=True), "a11y", "focus-indicator"),
    ("no-scene-name", "flow_diagram", _debug(noSceneLabel=True), "a11y", "scene-name"),
    ("slow-frames", "step_timeline", _debug(busyMs=120), "perf", "slow-frames"),
]


def build(name: str) -> tuple[dict, str, str]:
    for n, golden, mutate, stage, check in MUTATIONS:
        if n == name:
            spec = copy.deepcopy(load_golden(golden))
            mutate(spec)
            return spec, stage, check
    raise KeyError(name)
