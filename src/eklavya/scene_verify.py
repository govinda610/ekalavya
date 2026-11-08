"""Scene verifier: deterministic gate for generated interactive scenes.

Drives a scene through the engine contract (``window.EkScene.mount(container, spec)`` -> player with
``seek/play/pause/setParam/step/duration/sceneGraph()/errors``) in headless Chrome and checks it, stage by stage,
following docs/research/SCENE_VERIFICATION_PIPELINE.md. Fails closed: a stage that crashes counts as failed.

    python -m eklavya scene-verify spec.json --out report_dir

Stages: 0 lint, 1 math, 2 load, 3 geometry (4 viewports), 4 timeline, 5 interaction fuzz, 6 accessibility,
7 performance, then optional judge hooks (outline / vlm / final) and an approval store keyed by content hash.
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import math
import os
import random
import re
import sqlite3
import statistics
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from .scene_verify_semantic import semantic_findings
from .scene_verify_checks import (
    Finding, INK_CELL_MIN_SHARE, INK_CELL_PX, INK_EDGE_PX, INK_GAP_CELLS, INK_MIN_CLUSTER_FRAC, INK_MIN_DISTANCE, check_contrast, check_fill, check_ink_fill, enrich, geometry_findings, has_text, shown, signature,
)

PIPELINE_VERSION = "1"
STATIC_DIR = Path(__file__).parent / "static"
ENGINE_DIR = STATIC_DIR / "scenes"
ENGINE_CANDIDATES = ("engine.js", "ekscene.js", "index.js")

# ---- thresholds ----
VIEWPORTS = {"desktop": (1440, 900), "tablet": (768, 1024), "phone": (390, 844), "phone-landscape": (844, 390)}
REFLOW_VIEWPORT = (320, 568)
MAX_SPEC_BYTES = 200_000
MAX_DURATION_S = 120.0
MIN_STEP_S = 0.3
LOAD_BUDGET_MS = 3000          # EkScene.mount() until first state
LOAD_BUDGET_3D_MS = 8000       # 3D scenes also start WebGL (software GL in CI)
PAGE_BUDGET_MS = 8000          # navigation until ready (includes engine download)
TIMELINE_SAMPLES = 11
FLICKER_STEP_S = 0.05
FLICKER_WINDOW_S = 0.5
FLICKER_MAX_TOGGLES = 3
FLICKER_MAX_SCAN_S = 30.0
TRANSITION_OVERLAP_MAX_FRAC = 0.25
FUZZ_ACTIONS = 40
FUZZ_SEED = 7
SEEK_P95_MS = 50.0
SEEK_MAX_MS = 200.0
PERF_SEEKS = 40
AUTOPLAY_WINDOW_S = 3.0        # a scene with a timeline must visibly move this soon after load
AUTOPLAY_POLL_S = 0.25
TARGET_MIN_PX = 24
TARGET_RECOMMENDED_PX = 44
MAX_REST_FRAMES = 8
STAGE_ORDER = ["lint", "math", "semantic", "load", "motion", "geometry", "timeline", "fuzz", "a11y", "perf", "outline", "vlm", "final"]
REF_KEYS = ("labels", "annotates", "contains", "on", "axes", "target", "targets")
STEP_REF_KEYS = ("show", "hide", "focus", "target", "targets")
MATH_FUNCS = {"sin", "cos", "tan", "exp", "log", "ln", "sqrt", "abs", "pi", "e", "min", "max", "tanh", "sigmoid",
              "relu", "floor", "ceil", "sign", "pow", "atan", "asin", "acos"}
EXTERNAL_URL = re.compile(r"(?:https?:)?//[A-Za-z0-9.-]+\.[A-Za-z]{2,}|javascript:|<\s*script|\beval\s*\(", re.I)

Judge = Callable[[dict], list[dict]]  # payload -> [{check, verdict: pass|fail|unsure, evidence, frame?}]


# ======================================================================================
# report types
# ======================================================================================
class StageResult:
    def __init__(self, name: str):
        self.name = name
        self.status = "pass"
        self.findings: list[Finding] = []
        self.measured: dict = {}
        self.seconds = 0.0

    def add(self, *fs: Finding) -> None:
        self.findings.extend(fs)
        if any(f.severity == "fail" for f in fs):
            self.status = "fail"

    def to_dict(self) -> dict:
        return {"stage": self.name, "status": self.status, "seconds": round(self.seconds, 2),
                "measured": self.measured, "findings": [f.to_dict() for f in self.findings]}


def _fail(stage: str, check: str, message: str, hint: str, **kw) -> Finding:
    return Finding(stage, check, "fail", message, hint, **kw)


def content_hash(spec: dict, engine_script: Path | None) -> str:
    canon = json.dumps(spec, sort_keys=True, separators=(",", ":"))
    engine = engine_script.read_bytes() if engine_script and engine_script.exists() else b""
    h = hashlib.sha256()
    for part in (PIPELINE_VERSION.encode(), canon.encode(), engine):
        h.update(hashlib.sha256(part).digest())
    return h.hexdigest()


# ======================================================================================
# step 0: spec contract / lint (no browser)
# ======================================================================================
def _walk_strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _walk_strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _walk_strings(x)


def _as_list(v) -> list:
    return v if isinstance(v, list) else ([] if v is None else [v])


def step_times(spec: dict, duration: float) -> list[float]:
    """Start time of each step: explicit `t`, else step `dur` weights normalised onto the scene duration."""
    steps = spec.get("steps") or []
    if not steps:
        return []
    if all(isinstance(s.get("t"), (int, float)) for s in steps):
        return [float(s["t"]) for s in steps]
    weights = [float(s["dur"]) if isinstance(s.get("dur"), (int, float)) and s["dur"] > 0 else 1.0 for s in steps]
    total = sum(weights)
    out, acc = [], 0.0
    for w in weights:
        out.append(duration * acc / total)
        acc += w
    return out


def stage_lint(spec) -> StageResult:
    r = StageResult("lint")
    if not isinstance(spec, dict):
        r.add(_fail("lint", "spec-shape", "spec must be a JSON object", "return one JSON object with objects[], params{}, steps[]"))
        return r
    size = len(json.dumps(spec))
    if size > MAX_SPEC_BYTES:
        r.add(_fail("lint", "spec-size", f"spec is {size} bytes (limit {MAX_SPEC_BYTES})", "remove objects or shorten text"))
    objects = spec.get("objects")
    if not isinstance(objects, list) or not objects:
        r.add(_fail("lint", "objects-missing", "spec has no objects[]", "add at least one object with a unique id"))
        return r
    ids: list[str] = []
    for n, o in enumerate(objects):
        oid = o.get("id") if isinstance(o, dict) else None
        if not isinstance(oid, str) or not oid:
            r.add(_fail("lint", "object-id", f"objects[{n}] has no string id", f"give objects[{n}] a unique short id such as 'obj{n}'"))
        elif oid in ids:
            r.add(_fail("lint", "duplicate-id", f"id '{oid}' is used twice", f"rename the second '{oid}' to a unique id", ids=[oid]))
        else:
            ids.append(oid)
        if isinstance(o, dict) and not (o.get("kind") or o.get("type")):
            r.add(_fail("lint", "object-kind", f"objects[{n}] has no kind/type", f"set type on objects[{n}]", ids=[str(oid)]))
    idset = set(ids)
    params = spec.get("params") or {}

    def exists(ref) -> bool:
        return str(ref).split(".")[0] in idset

    for o in objects:
        if not isinstance(o, dict):
            continue
        for key in REF_KEYS:
            if key == "labels" and not isinstance(o.get(key), str):
                continue  # a list under 'labels' is usually display text (e.g. array cell labels), not object ids
            for ref in _as_list(o.get(key)):
                if isinstance(ref, str) and not exists(ref):
                    r.add(_fail("lint", "missing-target", f"object '{o.get('id')}' field {key} points to unknown id '{ref}'",
                                f"change {key} of '{o.get('id')}' to an existing id: {sorted(idset)[:12]}", ids=[str(o.get("id"))]))
        for b in o.get("bind") or []:
            if b.get("param") not in params:
                r.add(_fail("lint", "unknown-param", f"object '{o.get('id')}' binds unknown param '{b.get('param')}'",
                            f"add param '{b.get('param')}' to params or bind to one of {sorted(params)}", ids=[str(o.get("id"))]))
    for name, p in params.items():
        if not (isinstance(p, dict) and all(isinstance(p.get(k), (int, float)) for k in ("min", "max", "value"))
                and p["min"] < p["max"] and p["min"] <= p["value"] <= p["max"]):
            r.add(_fail("lint", "param-range", f"param '{name}' needs numeric min < max and min <= value <= max",
                        f"fix min/max/value of param '{name}'"))

    duration = spec.get("duration", 0)
    if not isinstance(duration, (int, float)) or duration < 0 or duration > MAX_DURATION_S:
        r.add(_fail("lint", "duration", f"duration {duration!r} must be a number in [0, {MAX_DURATION_S:.0f}] seconds", "set a duration within the budget"))
        duration = 0
    steps = spec.get("steps") or []
    for n, s in enumerate(steps):
        if not isinstance(s, dict):
            r.add(_fail("lint", "step-shape", f"steps[{n}] must be an object", "use {caption, show:[ids]}"))
            continue
        for key in STEP_REF_KEYS:
            for ref in _as_list(s.get(key)):
                if isinstance(ref, str) and not exists(ref):
                    r.add(_fail("lint", "missing-step-target", f"steps[{n}].{key} refers to unknown object '{ref}'",
                                f"change steps[{n}].{key} to an existing object id or add an object with id '{ref}'"))
        for pname in (s.get("set") or {}):
            if pname not in params:
                r.add(_fail("lint", "unknown-param", f"steps[{n}].set uses unknown param '{pname}'", f"use one of {sorted(params)}"))
    for s in _walk_strings(spec):
        if EXTERNAL_URL.search(s):
            r.add(_fail("lint", "forbidden-content", f"spec contains an external URL, script or eval: {s[:60]!r}",
                        "remove URLs, scripts and eval; scenes must be self-contained data"))
            break
    r.measured = {"objects": len(objects), "steps": len(steps), "params": len(params), "bytes": size}
    return r


# ======================================================================================
# step 1: static math check (no browser)
# ======================================================================================
def _compile_expr(expr: str, names: list[str]):
    import sympy
    ids = set(re.findall(r"[A-Za-z_]\w*", expr))
    unknown = ids - MATH_FUNCS - set(names)
    if unknown:
        raise ValueError(f"unknown identifier(s) {sorted(unknown)}")
    if re.search(r"[^\w\s+\-*/^().,]", expr):
        raise ValueError("illegal character in expression")
    local = {n: sympy.Symbol(n) for n in names}
    local.update({"ln": sympy.log, "pi": sympy.pi, "e": sympy.E, "abs": sympy.Abs, "sign": sympy.sign,
                  "relu": lambda v: sympy.Max(0, v), "sigmoid": lambda v: 1 / (1 + sympy.exp(-v))})
    parsed = sympy.sympify(expr.replace("^", "**"), locals=local)
    return sympy.lambdify([local[n] for n in names], parsed, "math")


def stage_math(spec: dict) -> StageResult:
    r = StageResult("math")
    params = spec.get("params") or {}
    exprs = [o for o in spec.get("objects", []) if isinstance(o, dict) and isinstance(o.get("expr"), str)]
    compiled = {}
    for o in exprs:
        names = ["x", "y", *params]
        try:
            fn = _compile_expr(o["expr"], names)
        except Exception as e:  # noqa: BLE001 - any parse failure is a finding
            r.add(_fail("math", "expr-invalid", f"expression of '{o['id']}' ({o['expr']!r}) is invalid: {e}",
                        f"rewrite expr of '{o['id']}' using only x, y, params {sorted(params)} and {sorted(MATH_FUNCS)[:8]}...", ids=[o["id"]]))
            continue
        compiled[o["id"]] = (fn, names, o)
        lo, hi = _xrange(o)
        corners = [(p["min"], p["max"]) for p in params.values()]
        bad = None
        for pv in ({n: c[k] for n, c in zip(params, corners)} for k in (0, 1)):
            for i in range(21):
                x = lo + (hi - lo) * i / 20
                try:
                    val = fn(*[{"x": x, "y": x}.get(n, pv.get(n)) for n in names])
                    if not (isinstance(val, (int, float)) and math.isfinite(val)):
                        bad = (x, pv)
                except (ZeroDivisionError, ValueError, OverflowError):
                    bad = (x, pv)
        if bad:
            r.add(_fail("math", "expr-nonfinite", f"expression of '{o['id']}' is undefined or infinite at x={bad[0]:.3g} with params {bad[1]}",
                        f"change expr of '{o['id']}' or restrict its x range to avoid the singularity", ids=[o["id"]]))
    for c in spec.get("checks") or []:  # [{object, at:{x:..,a:..}, equals, tol}]
        entry = compiled.get(c.get("object"))
        if not entry:
            r.add(_fail("math", "check-target", f"math check refers to unknown/invalid object {c.get('object')!r}", "point the check at an object with expr"))
            continue
        fn, names, o = entry
        try:
            got = fn(*[c["at"].get(n, params.get(n, {}).get("value", 0)) for n in names])
        except Exception as e:  # noqa: BLE001
            r.add(_fail("math", "check-eval", f"could not evaluate check on '{o['id']}': {e}", "fix the check inputs", ids=[o["id"]]))
            continue
        if abs(got - c["equals"]) > c.get("tol", 1e-6) * max(1.0, abs(c["equals"])):
            r.add(_fail("math", "expr-mismatch", f"'{o['id']}' evaluates to {got:.6g} at {c['at']} but the spec expects {c['equals']}",
                        f"correct expr of '{o['id']}' (or the expected value) so they agree", ids=[o["id"]], measured={"got": got}, threshold={"expected": c["equals"]}))
    r.measured = {"expressions": len(exprs), "checks": len(spec.get("checks") or [])}
    return r


def _xrange(o: dict) -> tuple[float, float]:
    for lo, hi in (("xmin", "xmax"),):
        if isinstance(o.get(lo), (int, float)) and isinstance(o.get(hi), (int, float)):
            return float(o[lo]), float(o[hi])
    xr = o.get("xRange") or o.get("xrange")
    if isinstance(xr, list) and len(xr) >= 2:
        return float(xr[0]), float(xr[1])
    return -4.0, 4.0


# ======================================================================================
# browser plumbing
# ======================================================================================
class SceneServer:
    """Serves the host page, the spec, the engine directory and the app's static dir on localhost."""

    def __init__(self, spec: dict, engine_script: Path):
        self.spec_json = json.dumps(spec).encode()
        self.engine_script = engine_script
        module = engine_script.suffix == ".mjs" or bool(re.search(rb"^\s*(import|export)\s", engine_script.read_bytes(), re.M))
        resolved = engine_script.resolve()
        # an engine inside the app's static dir keeps its real URL so its relative imports (../katex, vendor) resolve
        engine_url = f"/static/{resolved.relative_to(STATIC_DIR.resolve())}" if STATIC_DIR.resolve() in resolved.parents else f"/engine/{engine_script.name}"
        self.host = HOST_PAGE.replace("{engine}", engine_url).replace("{type}", ' type="module"' if module else "").encode()
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):  # silence
                pass

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/__host.html":
                    return self._send(200, server.host, "text/html")
                if path == "/__spec.json":
                    return self._send(200, server.spec_json, "application/json")
                if path == "/favicon.ico":
                    return self._send(204, b"", "image/x-icon")
                for prefix, root in (("/engine/", server.engine_script.parent), ("/static/", STATIC_DIR)):
                    if path.startswith(prefix):
                        target = (root / path[len(prefix):]).resolve()
                        if root.resolve() in target.parents and target.is_file():
                            ctype = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json",
                                     ".woff2": "font/woff2", ".woff": "font/woff", ".svg": "image/svg+xml"}.get(target.suffix, "application/octet-stream")
                            return self._send(200, target.read_bytes(), ctype)
                self._send(404, b"not found", "text/plain")

            def _send(self, code, body, ctype):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/__host.html"


HOST_PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>.ek-hint{display:none !important}</style>  <!-- the replay pill appears after wall-clock time and would make frame hashes differ -->
<body style="margin:0;background:#fff">
<div id="ek" style="width:100%;max-width:960px"></div>
<script{type} src="{engine}"></script>
<script type="module">
const spec = await (await fetch('/__spec.json')).json();
window.__longTasks = [];
try { new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__longTasks.push(e.duration); }).observe({entryTypes: ['longtask']}); } catch (e) {}
const t0 = performance.now();
try {
  window.__player = window.EkScene.mount(document.getElementById('ek'), spec, {autoplay: location.search.includes('autoplay')});
  if (window.__player && window.__player.ready) await window.__player.ready;
  window.__mountMs = performance.now() - t0;
} catch (e) { window.__mountError = String(e && e.message || e); console.error(e); }
window.__ready = true;
</script>
"""

JS_SNAP = """() => {
  const p = window.__player, c = document.querySelector('[data-ek-scene]');
  const cr = c.getBoundingClientRect();
  const st = c.querySelector('[data-ek-stage],.ek-stage'), sr = st ? st.getBoundingClientRect() : cr;
  const live = [...c.querySelectorAll('[aria-live],[role=status],[role=log]')].map(e => e.textContent.trim()).join(' | ');
  return {graph: p.sceneGraph(), width: sr.right - cr.left, height: sr.bottom - cr.top, errors: (p.errors || []).slice(), live};
}"""

# text that sticks out of the nearest ancestor that clips it (overflow hidden/clip), or is cut with an ellipsis
JS_CLIPPED = """() => {
  const c = document.querySelector('[data-ek-scene]'), bad = [];
  const clipper = (el) => { for (let n = el.parentElement; n && n !== c; n = n.parentElement) { const cs = getComputedStyle(n); if (/hidden|clip/.test(cs.overflowX + cs.overflowY)) return n; } return null; };
  const walker = document.createTreeWalker(c, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = node.textContent.trim(), el = node.parentElement;
    if (!text || getComputedStyle(el).visibility === 'hidden' || el.closest('[hidden]')) continue;
    const range = document.createRange(); range.selectNodeContents(node);
    const tr = range.getBoundingClientRect(), box = clipper(el);
    if (tr.width === 0 || tr.height === 0) continue;
    const cs = getComputedStyle(el), id = (el.closest('[data-ek-id]') || {dataset: {}}).dataset.ekId || el.className || el.tagName;
    if (cs.textOverflow === 'ellipsis' && el.scrollWidth > el.clientWidth + 1) { bad.push({id, text: text.slice(0, 40), by: el.scrollWidth - el.clientWidth}); continue; }
    if (/hidden|auto|scroll/.test(cs.overflowX) && el.scrollWidth > el.clientWidth + 1) { bad.push({id, text: text.slice(0, 40), by: el.scrollWidth - el.clientWidth}); continue; }
    if (!box) continue;
    const br = box.getBoundingClientRect(), by = Math.max(tr.right - br.right, br.left - tr.left, tr.bottom - br.bottom, br.top - tr.top);
    if (by > 1) bad.push({id, text: text.slice(0, 40), by: Math.round(by)});
  }
  return bad;
}"""

HASH_MAX_TRIES = 4
HASH_BLOCK_PX = 4           # WebGL scenes: compare 4x4 block means, quantised, because GPU rasterisation differs by a few levels in a few pixels between loads
HASH_LEVEL = 16
NOISE_CHANNEL_DELTA = 16    # 2D frames: a pixel differs only if some channel moves by more than this (of 255)
NOISE_MAX_PIXELS = 64       # ...and the frames are the same picture unless more pixels than this differ (Chrome anti-aliasing noise)
HASH_3D_DELAY_MS = 150      # let a WebGL frame reach the compositor before the first screenshot
JS_COARSE = """async ({png, block, level}) => {
  const img = await new Promise(r => { const i = new Image(); i.onload = () => r(i); i.src = 'data:image/png;base64,' + png; });
  const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0);
  const d = g.getImageData(0, 0, c.width, c.height).data, out = [];
  for (let y = 0; y + block <= c.height; y += block) for (let x = 0; x + block <= c.width; x += block) {
    for (let ch = 0; ch < 3; ch++) {
      let sum = 0;
      for (let j = 0; j < block; j++) for (let i = 0; i < block; i++) sum += d[((y + j) * c.width + x + i) * 4 + ch];
      out.push(Math.floor(sum / (block * block) / level));
    }
  }
  return out.join(',');
}"""
JS_PIXEL_DIFF = """async ({a, b, delta}) => {
  const load = (png) => new Promise(r => { const i = new Image(); i.onload = () => r(i); i.src = 'data:image/png;base64,' + png; });
  const pixels = async (png) => { const i = await load(png); const c = document.createElement('canvas'); c.width = i.width; c.height = i.height;
    const g = c.getContext('2d'); g.drawImage(i, 0, 0); return [i.width, i.height, g.getImageData(0, 0, i.width, i.height).data]; };
  const [wa, ha, da] = await pixels(a), [wb, hb, db] = await pixels(b);
  if (wa !== wb || ha !== hb) return wa * ha + wb * hb;
  let n = 0;
  for (let i = 0; i < da.length; i += 4) if (Math.abs(da[i] - db[i]) > delta || Math.abs(da[i + 1] - db[i + 1]) > delta || Math.abs(da[i + 2] - db[i + 2]) > delta) n++;
  return n;
}"""
JS_STAGE_HTML = "() => { const c = document.querySelector('[data-ek-scene]'); const st = c.querySelector('[data-ek-stage],.ek-stage') || c; return st.outerHTML; }"
JS_SETTLE = "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"

JS_AUDIT = """() => {
  const c = document.querySelector('[data-ek-scene]');
  const nameOf = (el) => {
    const lb = el.getAttribute('aria-labelledby');
    return (el.getAttribute('aria-label') || (lb ? lb.split(/\\s+/).map(i => (document.getElementById(i) || {}).textContent || '').join(' ') : '')
      || (el.labels && el.labels.length ? el.labels[0].textContent : '') || el.getAttribute('title')
      || (['BUTTON', 'A'].includes(el.tagName) ? el.textContent : '') || '').trim();
  };
  const ctrls = [...c.querySelectorAll('input,button,select,textarea,[role=slider],[role=button],[tabindex]')].filter(e => (e.tabIndex >= 0 || e.disabled) && e.getClientRects().length > 0);
  ctrls.forEach((e, i) => e.setAttribute('data-ek-audit', i));
  return {
    sceneName: nameOf(c) || (c.getAttribute('role') === 'img' ? nameOf(c) : ''),
    controls: ctrls.map((e, i) => { const r = e.getBoundingClientRect(); return {i, tag: e.tagName, type: e.type || '', name: nameOf(e), w: r.width, h: r.height, disabled: !!e.disabled}; }),
    liveRegions: [...document.querySelectorAll('[aria-live],[role=status],[role=log]')].length,
    canvasUnlabeled: [...c.querySelectorAll('canvas')].filter(e => !nameOf(e) && !nameOf(c)).length,
    scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth,
  };
}"""

JS_FLICKER = """async ({duration, step, win, maxToggles}) => {
  const p = window.__player, prev = {}, hist = {}, bad = {};
  const n = Math.floor(duration / step);
  for (let i = 0; i <= n; i++) {
    await p.seek(i * step);
    for (const o of p.sceneGraph()) {
      const v = o.visible !== false;
      (hist[o.id] = hist[o.id] || []).push(prev[o.id] !== undefined && prev[o.id] !== v ? 1 : 0);
      prev[o.id] = v;
      const h = hist[o.id], w = Math.round(win / step);
      if (h.length >= w && h.slice(-w).reduce((a, b) => a + b, 0) > maxToggles) bad[o.id] = i * step;
    }
  }
  return bad;
}"""

JS_PERF = """async ({duration, count}) => {
  const p = window.__player, times = [];
  for (let i = 0; i < count; i++) {
    const t0 = performance.now();
    await p.seek(duration * (i % 11) / 10);
    times.push(performance.now() - t0);
  }
  return times;
}"""

JS_TEXT_FIT = """(ids) => ids.map((id) => {
  const e = document.querySelector(`[data-ek-scene] [data-ek-id="${CSS.escape(id)}"]`);
  return e && (e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1) ? id : null;
}).filter(Boolean)"""

JS_PIXELS = """async ({png, boxes}) => {
  const bmp = await createImageBitmap(await (await fetch('data:image/png;base64,' + png)).blob());
  const cv = document.createElement('canvas'); cv.width = bmp.width; cv.height = bmp.height;
  const g = cv.getContext('2d', {willReadFrequently: true}); g.drawImage(bmp, 0, 0);
  const lum = (r, gg, b) => { const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(gg) + 0.0722 * f(b); };
  const out = [];
  for (const b of boxes) {
    const x = Math.max(0, Math.floor(b.x)), y = Math.max(0, Math.floor(b.y));
    const w = Math.min(bmp.width - x, Math.ceil(b.w)), h = Math.min(bmp.height - y, Math.ceil(b.h));
    if (w < 1 || h < 1) continue;
    const d = g.getImageData(x, y, w, h).data, buckets = {};
    for (let i = 0; i < d.length; i += 4) {
      const k = (d[i] >> 4) + ',' + (d[i + 1] >> 4) + ',' + (d[i + 2] >> 4);
      const e = buckets[k] || (buckets[k] = {n: 0, r: 0, g: 0, b: 0}); e.n++; e.r += d[i]; e.g += d[i + 1]; e.b += d[i + 2];
    }
    const top = Object.values(buckets).sort((a, c) => c.n - a.n)[0];
    const bg = [top.r / top.n, top.g / top.n, top.b / top.n], lb = lum(...bg);
    let best = 0, fg = bg;
    for (let i = 0; i < d.length; i += 4) {
      const l = lum(d[i], d[i + 1], d[i + 2]), c = (Math.max(l, lb) + 0.05) / (Math.min(l, lb) + 0.05);
      if (c > best) { best = c; fg = [d[i], d[i + 1], d[i + 2]]; }
    }
    out.push({id: b.id, fg, bg});
  }
  return out;
}"""

JS_INK = """async ({png, cell, minShare, minDist, edge, gap, minCluster}) => {
  const bmp = await createImageBitmap(await (await fetch('data:image/png;base64,' + png)).blob());
  const cv = document.createElement('canvas'); cv.width = bmp.width; cv.height = bmp.height;
  const g = cv.getContext('2d', {willReadFrequently: true}); g.drawImage(bmp, 0, 0);
  const d = g.getImageData(0, 0, bmp.width, bmp.height).data, buckets = {};
  // the background is the commonest colour in the outer ring, so a stage filled edge to edge by content is not mistaken for background
  for (let y = 0; y < bmp.height; y++) for (let x = 0; x < bmp.width; x++) {
    if (Math.min(x, y, bmp.width - 1 - x, bmp.height - 1 - y) >= edge + 4) continue;
    const i = (y * bmp.width + x) * 4, k = (d[i] >> 4) + ',' + (d[i + 1] >> 4) + ',' + (d[i + 2] >> 4), e = buckets[k] || (buckets[k] = {n: 0, c: [0, 0, 0]});
    e.n++; e.c[0] += d[i]; e.c[1] += d[i + 1]; e.c[2] += d[i + 2];
  }
  const mode = Object.values(buckets).sort((a, b) => b.n - a.n)[0], top = mode.c.map((v) => v / mode.n);
  const cols = Math.ceil(bmp.width / cell), rows = Math.ceil(bmp.height / cell), ink = new Uint8Array(cols * rows);
  for (let cy = 0; cy < rows; cy++) for (let cx = 0; cx < cols; cx++) {
    let n = 0, hit = 0;
    for (let y = cy * cell; y < Math.min((cy + 1) * cell, bmp.height); y++) for (let x = cx * cell; x < Math.min((cx + 1) * cell, bmp.width); x++) {
      if (x < edge || y < edge || x >= bmp.width - edge || y >= bmp.height - edge) continue;
      const i = (y * bmp.width + x) * 4; n++;
      if (Math.hypot(d[i] - top[0], d[i + 1] - top[1], d[i + 2] - top[2]) > minDist) hit++;
    }
    if (n && hit / n >= minShare) ink[cy * cols + cx] = 1;
  }
  // merge ink cells that are within `gap` cells of each other, then take the union box of the clusters big enough to be the drawing
  const seen = new Uint8Array(cols * rows); let u = null;
  for (let s = 0; s < ink.length; s++) {
    if (!ink[s] || seen[s]) continue;
    let x0 = cols, y0 = rows, x1 = -1, y1 = -1; const stack = [s]; seen[s] = 1;
    while (stack.length) {
      const c = stack.pop(), cx = c % cols, cy = (c - cx) / cols;
      x0 = Math.min(x0, cx); y0 = Math.min(y0, cy); x1 = Math.max(x1, cx); y1 = Math.max(y1, cy);
      for (let dy = -gap; dy <= gap; dy++) for (let dx = -gap; dx <= gap; dx++) {
        const nx = cx + dx, ny = cy + dy;
        if (nx < 0 || ny < 0 || nx >= cols || ny >= rows) continue;
        const k = ny * cols + nx; if (ink[k] && !seen[k]) { seen[k] = 1; stack.push(k); }
      }
    }
    if ((x1 - x0 + 1) * (y1 - y0 + 1) < cols * rows * minCluster) continue;  // a lone title or legend is not the drawing
    u = u ? [Math.min(u[0], x0), Math.min(u[1], y0), Math.max(u[2], x1), Math.max(u[3], y1)] : [x0, y0, x1, y1];
  }
  return {w: bmp.width, h: bmp.height, box: u && [u[0] * cell, u[1] * cell, Math.min((u[2] + 1) * cell, bmp.width), Math.min((u[3] + 1) * cell, bmp.height)]};
}"""

JS_FILMSTRIP = """async ({frames, cols}) => {
  const imgs = [];
  for (const f of frames) imgs.push(await createImageBitmap(await (await fetch('data:image/png;base64,' + f.png)).blob()));
  const cw = Math.max(...imgs.map(i => i.width)), ch = Math.max(...imgs.map(i => i.height)) + 22;
  const rows = Math.ceil(frames.length / cols), cv = document.createElement('canvas');
  cv.width = cw * cols; cv.height = ch * rows;
  const g = cv.getContext('2d'); g.fillStyle = '#222'; g.fillRect(0, 0, cv.width, cv.height);
  g.font = '14px sans-serif';
  frames.forEach((f, k) => {
    const ox = (k % cols) * cw, oy = Math.floor(k / cols) * ch;
    g.fillStyle = '#fff'; g.fillText(f.caption, ox + 4, oy + 15);
    g.drawImage(imgs[k], ox, oy + 22);
    f.boxes.forEach((b, n) => {
      g.lineWidth = 2; g.strokeStyle = b.bad ? '#ff2d2d' : '#2dd4ff';
      g.strokeRect(ox + b.x, oy + 22 + b.y, b.w, b.h);
      g.fillStyle = b.bad ? '#ff2d2d' : '#2dd4ff'; g.fillText(String(n + 1), ox + b.x + 2, oy + 22 + b.y + 12);
    });
  });
  return cv.toDataURL('image/png').split(',')[1];
}"""


class Frame:
    """One rendered state. Two frames are the same picture when their DOM state (scene graph plus stage markup) is exactly equal AND
    their pixels agree up to raster noise. A real change (moved, recoloured or reworded object) changes the DOM, so it is never excused by close pixels."""

    def __init__(self, session: "Session", dom: str, png: bytes | None):
        self.session, self.dom, self.png = session, dom, png

    def __hash__(self) -> int:
        return hash(self.dom)

    def __eq__(self, other) -> bool:
        if not isinstance(other, Frame) or self.dom != other.dom:
            return False
        if self.png is None or self.png == other.png:   # WebGL frames already compare through their coarse hash inside `dom`
            return True
        noisy = self.session.page.evaluate(JS_PIXEL_DIFF, {"a": base64.b64encode(self.png).decode(), "b": base64.b64encode(other.png).decode(), "delta": NOISE_CHANNEL_DELTA})
        return noisy <= NOISE_MAX_PIXELS


class Session:
    """One browser context + page at a given viewport, with error capture."""

    def __init__(self, browser, server: SceneServer, vp: tuple[int, int], name: str, touch: bool = False, autoplay: bool = False):
        self.name, self.vp = name, vp
        self.ctx = browser.new_context(viewport={"width": vp[0], "height": vp[1]}, device_scale_factor=1, has_touch=touch)
        self.page = self.ctx.new_page()
        self.console_errors: list[str] = []
        self.external: list[str] = []
        self.page.on("console", lambda m: self.console_errors.append(m.text) if m.type == "error" else None)
        self.page.on("pageerror", lambda e: self.console_errors.append(f"uncaught: {e}"))
        self.page.route("**/*", self._route)
        self._origin = f"http://127.0.0.1:{server.port}"
        self.url = server.url + ("?autoplay=1" if autoplay else "")
        t0 = time.perf_counter()
        self.page.goto(self.url)
        self.page.wait_for_function("window.__ready === true", timeout=30000)
        self.player_duration = self.page.evaluate("(window.__player && window.__player.duration) || 0")
        self.page_ms = (time.perf_counter() - t0) * 1000
        self.mount_error = self.page.evaluate("window.__mountError || null")
        self.mount_ms = self.page.evaluate("window.__mountMs")

    def _route(self, route):
        url = route.request.url
        if url.startswith(self._origin) or url.startswith(("data:", "blob:")):
            route.continue_()
        else:
            self.external.append(url)
            route.abort()

    def close(self):
        self.ctx.close()

    # -- player access --
    def snap(self) -> dict:
        return self.page.evaluate(JS_SNAP)

    def at(self, t: float) -> dict:
        self.page.evaluate("async (t) => { await window.__player.seek(t); }", t)
        self.page.evaluate(JS_SETTLE)
        return self.snap()

    def call(self, expr: str, arg=None):
        """Run `async (arg) => expr` with the player in scope and let the frame settle."""
        res = self.page.evaluate(f"async (arg) => {{ const p = window.__player; const r = await ({expr}); return r; }}", arg)
        self.page.evaluate(JS_SETTLE)
        return res

    def shot(self) -> bytes:
        return self.page.locator("[data-ek-scene]").screenshot()

    def stage_shot(self) -> bytes:
        """PNG of the stage on a whole-pixel clip just inside its edge, so a fractional stage position (phone layouts)
        cannot pull a different sliver of the neighbouring element into the first row."""
        stage = self.page.locator("[data-ek-scene] [data-ek-stage], [data-ek-scene] .ek-stage")
        if not stage.count():
            return self.shot()
        x, y, w, h = stage.first.evaluate("e => { const r = e.getBoundingClientRect(); return [r.x + scrollX, r.y + scrollY, r.width, r.height]; }")
        x0, y0, x1, y1 = math.ceil(x), math.ceil(y), math.floor(x + w), math.floor(y + h)
        return self.page.screenshot(clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}, full_page=True)

    def hash(self) -> Frame:
        """The stage only (the drawing area), so moving a slider thumb does not count as a scene change.

        WebGL frames can reach the compositor a frame late, so re-shoot until two consecutive frames agree."""
        previous = None
        webgl = self.page.locator("[data-ek-scene] canvas").count() > 0
        if webgl:
            self.page.wait_for_timeout(HASH_3D_DELAY_MS)
        for _ in range(HASH_MAX_TRIES):
            shot = self.stage_shot()
            graph = signature(self.snap()["graph"])
            if webgl:
                coarse = self.page.evaluate(JS_COARSE, {"png": base64.b64encode(shot).decode(), "block": HASH_BLOCK_PX, "level": HASH_LEVEL})
                current = Frame(self, graph + hashlib.sha1(coarse.encode()).hexdigest(), None)
            else:
                current = Frame(self, graph + self.page.evaluate(JS_STAGE_HTML), shot)
            if current == previous:
                break
            previous = current
            self.page.evaluate(JS_SETTLE)
        return current

    def hash_at(self, t: float) -> Frame:
        self.at(t)
        return self.hash()

    def state_key(self) -> Frame:
        return self.hash()

    def errors(self) -> list[str]:
        player_errors = self.page.evaluate("(window.__player && window.__player.errors || []).slice()")
        return self.console_errors + [f"player: {e}" for e in player_errors] + [f"external request: {u}" for u in self.external]


def rest_times(spec: dict, duration: float) -> list[float]:
    times = {0.0, round(duration, 4), *[round(t, 4) for t in step_times(spec, duration)]}
    times = sorted(t for t in times if 0 <= t <= duration + 1e-9)
    if len(times) > MAX_REST_FRAMES:
        keep = [times[round(i * (len(times) - 1) / (MAX_REST_FRAMES - 1))] for i in range(MAX_REST_FRAMES)]
        times = sorted(set(keep))
    return times


# ======================================================================================
# stages 2-7
# ======================================================================================
def stage_load(run: "Run") -> StageResult:
    r = StageResult("load")
    s = run.session("desktop")
    r.measured = {"mount_ms": s.mount_ms, "page_ms": round(s.page_ms)}
    if s.mount_error:
        r.add(_fail("load", "mount-error", f"EkScene.mount threw: {s.mount_error}", "fix the exception reported (see message) and make sure the spec only uses supported object types"))
        return r
    has_api = s.page.evaluate("""() => { const p = window.__player; return !!p && ['seek','play','pause','setParam','step','sceneGraph'].every(k => typeof p[k] === 'function')
        && typeof p.duration === 'number' && !!document.querySelector('[data-ek-scene]') }""")
    if not has_api:
        r.add(_fail("load", "contract", "mount() did not return a player with seek/play/pause/setParam/step/sceneGraph/duration, or the container lacks data-ek-scene",
                    "return the player object from mount() and set data-ek-scene on the container"))
        return r
    budget = LOAD_BUDGET_3D_MS if run.spec.get("kind") == "3d" else LOAD_BUDGET_MS
    if s.mount_ms is not None and s.mount_ms > budget:
        r.add(_fail("load", "slow-mount", f"mount took {s.mount_ms:.0f}ms (budget {budget}ms)", "reduce object count or resolution"))
    if s.page_ms > PAGE_BUDGET_MS:
        r.add(_fail("load", "slow-page", f"page took {s.page_ms:.0f}ms to be ready (budget {PAGE_BUDGET_MS}ms)", "reduce bundle size"))
    errs = s.errors()
    if errs:
        r.add(_fail("load", "console-error", f"{len(errs)} error(s) on load: {errs[0][:160]}", "fix the first error; every console error, uncaught exception and external request fails the scene", measured={"errors": errs[:5]}))
    first = s.at(0) and s.hash()
    s2 = run.session("desktop", fresh=True)
    if s2.hash_at(0) != first:
        r.add(_fail("load", "nondeterministic-first-frame", "two fresh loads render different first frames", "remove Math.random()/Date.now() from the scene so the first frame is a pure function of the spec"))
    s2.close()
    return r


def stage_geometry(run: "Run") -> StageResult:
    r = StageResult("geometry")
    for name in VIEWPORTS:
        s = run.session(name)
        if s.mount_error:
            r.add(_fail("geometry", "mount-error", f"scene did not mount at {name}: {s.mount_error}", "fix the mount error", viewport=name))
            continue
        frames = []
        for t in run.rest_ts(s):
            snap = s.at(t)
            items = enrich(snap["graph"], run.spec)
            r.add(*geometry_findings(items, run.spec, snap["width"], snap["height"], "geometry", name, t))
            shot = s.shot()
            texts = [i for i in shown(items) if has_text(i) and _inside(i, snap["width"], snap["height"])]
            fonts = {i["id"]: i.get("fontSize") or 0 for i in texts}
            boxes = [{"id": i["id"], **i["box"]} for i in texts]
            for oid in s.page.evaluate(JS_TEXT_FIT, [i["id"] for i in texts]):
                r.add(_fail("geometry", "text-fit", f"text '{oid}' does not fit its box at {name}",
                            f"shorten the text of '{oid}', widen its box, or allow it to wrap onto a second line", ids=[oid], viewport=name, t=t))
            for clipped in s.page.evaluate(JS_CLIPPED):
                if any(i["id"] == clipped["id"] and i.get("offscreenOk") for i in items):
                    continue
                r.add(_fail("geometry", "clipped-text", f"text '{clipped['text']}' in '{clipped['id']}' is cut off by {clipped['by']}px at {name}",
                            f"make '{clipped['id']}' wider or taller, shorten the text, or let it wrap instead of clipping", ids=[str(clipped["id"])], viewport=name, t=t))
            if boxes:
                r.add(*_contrast(s, shot, boxes, fonts, name, t))
            if t == run.duration:  # the finished picture; earlier steps are allowed to be sparse
                r.add(*check_fill(items, snap["width"], snap["height"], "geometry", name, t, is_3d=run.spec.get("kind") == "3d"))
                if run.spec.get("kind") != "3d":   # ink area means nothing for wireframes, axes and translucent surfaces; 3D is gated by the bbox span rule
                    ink = s.analyzer.evaluate(JS_INK, {"png": base64.b64encode(s.stage_shot()).decode(), "cell": INK_CELL_PX,
                                                       "minShare": INK_CELL_MIN_SHARE, "edge": INK_EDGE_PX, "gap": INK_GAP_CELLS, "minCluster": INK_MIN_CLUSTER_FRAC, "minDist": INK_MIN_DISTANCE})
                    r.add(*check_ink_fill(ink, "geometry", name, t))
            bad = {i for f in r.findings if f.viewport == name and f.t == t and f.severity == "fail" for i in f.ids}
            frames.append({"png": base64.b64encode(shot).decode(), "caption": f"{name} t={t:g}",
                           "boxes": [{**i["box"], "bad": i["id"] in bad} for i in shown(items)]})
        run.frames[name] = frames
        for e in s.errors():
            r.add(_fail("geometry", "console-error", f"error while rendering at {name}: {e[:160]}", "fix the error", viewport=name))
            break
    return r


def _inside(item: dict, width: float, height: float) -> bool:
    b = item["box"]
    return b["x"] >= -1 and b["y"] >= -1 and b["x"] + b["w"] <= width + 1 and b["y"] + b["h"] <= height + 1


def _contrast(s: Session, shot: bytes, boxes: list[dict], fonts: dict, name: str, t: float) -> list[Finding]:
    measures = s.analyzer.evaluate(JS_PIXELS, {"png": base64.b64encode(shot).decode(), "boxes": boxes})
    return check_contrast(measures, fonts, "geometry", name, t)


def stage_timeline(run: "Run") -> StageResult:
    r = StageResult("timeline")
    duration = run.duration
    if duration > MAX_DURATION_S:
        r.add(_fail("timeline", "over-budget", f"duration {duration:.0f}s exceeds {MAX_DURATION_S:.0f}s", "shorten the scene"))
    starts = step_times(run.spec, duration)
    for a, b in zip(starts, starts[1:]):
        if 0 < b - a < MIN_STEP_S:
            r.add(_fail("timeline", "step-too-fast", f"a step lasts {b - a:.2f}s (min {MIN_STEP_S}s)", "give each step at least 0.3s or merge it into its neighbour", measured={"seconds": round(b - a, 3)}))
    for name in ("desktop", "phone"):
        s = run.session(name)
        if s.mount_error:
            continue
        samples = sorted({round(duration * i / (TIMELINE_SAMPLES - 1), 4) for i in range(TIMELINE_SAMPLES)} | set(starts))
        rest = set(run.rest_ts(s))
        hashes, interior_bad, interior_n = {}, 0, 0
        for t in samples:
            snap = s.at(t)
            hashes[t] = s.state_key()
            if t in rest:
                continue
            interior_n += 1
            items = enrich(snap["graph"], run.spec)
            tt = [f for f in geometry_findings(items, run.spec, snap["width"], snap["height"], "timeline", name, t)
                  if f.check == "overlap" and f.severity == "fail"]
            interior_bad += bool(tt)
        if interior_n and interior_bad / interior_n > TRANSITION_OVERLAP_MAX_FRAC:
            r.add(_fail("timeline", "transition-overlap", f"{interior_bad}/{interior_n} in-between frames have colliding text at {name}",
                        "stagger the motion so labels never cross each other while moving, or hide one while the other passes", viewport=name))
        for i, (a, b) in enumerate(zip(starts, starts[1:] + [duration])):
            if b > a and hashes.get(round(a, 4)) is not None and hashes.get(round(a, 4)) == hashes.get(round(b, 4)) and i < len(starts) - 1:
                r.add(_fail("timeline", "noop-step", f"step {i + 1} (t={a:g}s) looks identical to the next step", f"make step {i + 1} change something visible (show/hide/move an object) or remove it", viewport=name))
        if duration > 0 and len(set(hashes.values())) == 1:
            r.add(_fail("timeline", "static-timeline", f"nothing changes over {duration:g}s at {name}", "animate something, add steps, or set duration to 0", viewport=name))
        mid = duration / 2
        before = s.at(mid) and s.hash()
        s.at(0)
        s.at(duration)
        if s.hash_at(mid) != before:
            r.add(_fail("timeline", "nondeterministic-seek", f"state at t={mid:g}s differs after seeking away and back at {name}",
                        "make the scene a pure function of (spec, params, t): do not accumulate state between seek() calls", viewport=name))
        for e in s.errors():
            r.add(_fail("timeline", "console-error", f"error during timeline sampling at {name}: {e[:160]}", "fix the error", viewport=name))
            break
    s = run.session("desktop")
    if duration > 0 and not s.mount_error:
        bad = s.page.evaluate(JS_FLICKER, {"duration": min(duration, FLICKER_MAX_SCAN_S), "step": FLICKER_STEP_S, "win": FLICKER_WINDOW_S, "maxToggles": FLICKER_MAX_TOGGLES})
        for oid, at in bad.items():
            r.add(_fail("timeline", "flicker", f"'{oid}' toggles visibility more than {FLICKER_MAX_TOGGLES} times in {FLICKER_WINDOW_S}s (around t={at:.2f}s)",
                        f"stop '{oid}' from blinking: show it once per step instead of toggling", ids=[oid], t=at))
    return r


def stage_fuzz(run: "Run") -> StageResult:
    r = StageResult("fuzz")
    params = run.spec.get("params") or {}
    steps = run.spec.get("steps") or []
    rng = random.Random(FUZZ_SEED)
    for name in ("desktop", "phone"):
        s = run.session(name)
        if s.mount_error:
            continue
        s.at(0)
        base_key = s.state_key()

        def invariants(tag: str, ids_hint: str = ""):
            snap = s.snap()
            for f in geometry_findings(enrich(snap["graph"], run.spec), run.spec, snap["width"], snap["height"], "fuzz", name, None):
                if f.severity == "fail" and f.check in ("overlap", "off-viewport", "behind-camera", "text-hidden-behind-shape"):
                    f.message += f" [{tag}]"
                    if f.check == "overlap" and any(i.endswith(".label") for i in f.ids):
                        f.severity = "warn"   # a slider extreme that brings two labels together (v near A v) is inherent, not a layout bug
                    r.add(f)

        for pname, p in params.items():
            s.at(run.duration)   # judge sliders on the finished picture: objects they drive may not appear until a later step
            keys = {}
            for label, v in (("min", p["min"]), ("mid", (p["min"] + p["max"]) / 2), ("max", p["max"])):
                s.call("p.setParam(arg[0], arg[1])", [pname, v])
                keys[label] = s.state_key()
                if label != "mid":
                    invariants(f"param {pname}={label}")
            if len(set(keys.values())) == 1:
                r.add(_fail("fuzz", "dead-slider", f"changing param '{pname}' from {p['min']} to {p['max']} changes nothing on screen at {name}",
                            f"bind param '{pname}' to an object (expr, position or size) so the slider has a visible effect, or delete the param", viewport=name))
            s.call("p.setParam(arg[0], arg[1])", [pname, p["value"]])
            s.at(0)
            if s.state_key() != base_key:
                r.add(_fail("fuzz", "irreversible", f"returning param '{pname}' to its default does not restore the original frame at {name}",
                            "make rendering a pure function of (spec, params, t); clear leftovers from the previous value", viewport=name))
        for k in range(s.page.evaluate("document.querySelector('[data-ek-scene]').querySelectorAll('input[type=range]').length")):
            slider = s.page.locator("[data-ek-scene] input[type=range]").nth(k)
            lo, hi = slider.get_attribute("min"), slider.get_attribute("max")
            if not slider.is_visible() or float(hi) <= float(lo):
                continue
            set_slider = "(el, v) => { el.value = v; el.dispatchEvent(new Event('input', {bubbles: true})); }"
            slider.evaluate(set_slider, lo)
            a = s.state_key()
            slider.evaluate(set_slider, hi)
            b = s.state_key()
            if a == b:
                r.add(_fail("fuzz", "dead-slider", f"on-screen slider #{k + 1} does nothing when moved from {lo} to {hi} at {name}",
                            "connect the slider's input handler to player.setParam and re-render", viewport=name))
        if len(steps) >= 2:
            s.at(0)
            s.call("p.step(-100)")
            seen = [s.state_key()]
            for _ in range(len(steps) - 1):
                s.call("p.step(1)")
                seen.append(s.state_key())
            for i in range(len(seen) - 1):
                if seen[i] == seen[i + 1]:
                    r.add(_fail("fuzz", "noop-step", f"p.step(1) from step {i + 1} to {i + 2} changes nothing at {name}", "make each step reveal, hide, move or change something", viewport=name))
            back = []
            for _ in range(len(steps) - 1):
                s.call("p.step(-1)")
                back.append(s.state_key())
            if [seen[-2 - i] for i in range(len(seen) - 1)] != back:
                r.add(_fail("fuzz", "step-back-mismatch", f"stepping back does not reproduce the states seen going forward at {name}", "fix Previous so it restores the earlier step's exact state", viewport=name))
        if run.spec.get("kind") == "3d" or run.spec.get("orbit"):
            before = s.state_key()
            box = s.page.locator("[data-ek-scene]").bounding_box()
            cx, cy = box["x"] + box["width"] / 2, box["y"] + min(box["height"], run.snap_height(s)) / 2
            s.page.mouse.move(cx, cy)
            s.page.mouse.down()
            s.page.mouse.move(cx + 60, cy + 20, steps=6)
            s.page.mouse.up()
            s.page.evaluate(JS_SETTLE)
            if s.state_key() == before:
                r.add(_fail("fuzz", "dead-orbit", f"dragging the 3D view does not change the scene at {name}", "enable orbit controls on the scene container", viewport=name))
        # seeded random walk: no errors and geometry invariants hold in every visited state
        for n in range(FUZZ_ACTIONS if name == "desktop" else FUZZ_ACTIONS // 4):
            choice = rng.choice(["param", "seek", "step"] if params and steps else ["param", "seek"] if params else ["seek"] + (["step"] if steps else []))
            if choice == "param":
                pname = rng.choice(list(params))
                p = params[pname]
                s.call("p.setParam(arg[0], arg[1])", [pname, rng.uniform(p["min"], p["max"])])
            elif choice == "seek":
                s.at(rng.uniform(0, run.duration))
            else:
                s.call("p.step(arg)", rng.choice([-1, 1]))
            invariants(f"random walk action {n} ({choice})")
        for e in s.errors():
            r.add(_fail("fuzz", "console-error", f"error during interaction at {name}: {e[:160]}", "fix the error thrown by the handler (message shown)", viewport=name))
            break
    # keep only one copy of identical findings (the walk revisits states)
    seen_keys, unique = set(), []
    for f in r.findings:
        k = (f.check, f.message, f.viewport)
        if k not in seen_keys:
            seen_keys.add(k)
            unique.append(f)
    r.findings = unique
    return r


def stage_a11y(run: "Run") -> StageResult:
    r = StageResult("a11y")
    for name in ("desktop", "phone"):
        s = run.session(name)
        if s.mount_error:
            continue
        audit = s.page.evaluate(JS_AUDIT)
        if not audit["sceneName"]:
            r.add(_fail("a11y", "scene-name", "the scene container has no accessible name", "set aria-label (one sentence saying what the scene shows) on the element with data-ek-scene", viewport=name))
        if audit["canvasUnlabeled"]:
            r.add(_fail("a11y", "canvas-alt", f"{audit['canvasUnlabeled']} canvas element(s) have no text alternative", "give the canvas role=img and an aria-label", viewport=name))
        for c in audit["controls"]:
            if not c["name"]:
                r.add(_fail("a11y", "control-name", f"{c['tag'].lower()} control #{c['i'] + 1} has no accessible name", "add aria-label describing what the control changes (e.g. 'stiffness')", viewport=name))
            if min(c["w"], c["h"]) < TARGET_MIN_PX:
                r.add(_fail("a11y", "target-size", f"control '{c['name'] or c['i']}' is {c['w']:.0f}x{c['h']:.0f}px (min {TARGET_MIN_PX})", f"make the control at least {TARGET_MIN_PX}px in both directions ({TARGET_RECOMMENDED_PX}px on phones)", viewport=name))
            elif name == "phone" and min(c["w"], c["h"]) < TARGET_RECOMMENDED_PX:
                r.add(Finding("a11y", "target-size", "warn", f"control '{c['name'] or c['i']}' is {c['w']:.0f}x{c['h']:.0f}px; {TARGET_RECOMMENDED_PX}px recommended on phones", f"enlarge it to {TARGET_RECOMMENDED_PX}px", viewport=name))
        if run.spec.get("steps") and audit["liveRegions"] == 0:
            r.add(_fail("a11y", "live-region", "no aria-live region announces the scene state", "add an element with aria-live='polite' that holds the current step caption", viewport=name))
        _keyboard(s, audit, r, name)
        if name == "desktop":
            rests = run.rest_ts(s)
            lives = [s.at(t)["live"] for t in rests]
            if len(run.spec.get("steps") or []) >= 2 and audit["liveRegions"] and len(set(lives)) < 2:
                r.add(_fail("a11y", "live-region-static", "the aria-live text is identical in every step", "update the live region with each step's caption so screen-reader users hear the change"))
            run.narration = lives
    reflow = run.session("reflow")
    if not reflow.mount_error:
        a = reflow.page.evaluate(JS_AUDIT)
        if a["scrollW"] > a["innerW"] + 1:
            r.add(_fail("a11y", "reflow", f"page scrolls horizontally at 320px width (content {a['scrollW']}px)", "let the scene shrink to the container width; no fixed pixel widths", viewport="reflow-320"))
    return r


def _keyboard(s: Session, audit: dict, r: StageResult, name: str) -> None:
    ctrls = [c for c in audit["controls"] if not c["disabled"]]
    if not ctrls:
        return
    s.page.evaluate("() => { document.activeElement && document.activeElement.blur(); }")
    s.page.evaluate("document.body.focus()")
    reached, ring_missing = [], []
    for _ in range(len(ctrls) + 2):
        s.page.keyboard.press("Tab")
        idx = s.page.evaluate("() => { const e = document.activeElement; return e && e.getAttribute ? e.getAttribute('data-ek-audit') : null; }")
        if idx is None:
            continue
        idx = int(idx)
        if idx in reached:
            break
        reached.append(idx)
        box = s.page.locator(f"[data-ek-audit='{idx}']").bounding_box()
        if box and name == "desktop":
            clip = {"x": max(0, box["x"] - 6), "y": max(0, box["y"] - 6), "width": box["width"] + 12, "height": box["height"] + 12}
            focused = s.page.screenshot(clip=clip)
            s.page.evaluate("(i) => document.querySelector(`[data-ek-audit='${i}']`).blur()", idx)
            blurred = s.page.screenshot(clip=clip)
            s.page.evaluate("(i) => document.querySelector(`[data-ek-audit='${i}']`).focus()", idx)
            if focused == blurred:
                ring_missing.append(ctrls_by_i(ctrls, idx))
    missing = [c for c in ctrls if c["i"] not in reached]
    if missing:
        r.add(_fail("a11y", "keyboard-unreachable", f"{len(missing)} control(s) cannot be reached with Tab: {[c['name'] or c['i'] for c in missing]}", "make each control a native input/button or give it tabindex=0", viewport=name))
    order = sorted(reached, key=lambda i: (round(_pos(s, i)[1] / 20), _pos(s, i)[0]))
    if reached != order:
        r.add(Finding("a11y", "focus-order", "warn", "Tab order does not follow the visual reading order", "reorder the DOM so Tab moves left-to-right, top-to-bottom", viewport=name))
    for label in ring_missing:
        r.add(_fail("a11y", "focus-indicator", f"control '{label}' shows no visible change when focused", "do not remove the outline; add a 2px focus outline with 3:1 contrast", viewport=name))
    for c in ctrls:
        if c["type"] == "range" and c["i"] in reached:
            loc = s.page.locator(f"[data-ek-audit='{c['i']}']")
            loc.focus()
            before = loc.input_value()
            s.page.keyboard.press("ArrowRight")
            if loc.input_value() == before:   # it may sit at its max (a scrub at the end), so try the other direction
                s.page.keyboard.press("ArrowLeft")
            if loc.input_value() == before:
                r.add(_fail("a11y", "keyboard-slider", f"slider '{c['name']}' does not respond to the arrow keys", "use <input type=range> or implement ArrowLeft/ArrowRight handlers", viewport=name))


def ctrls_by_i(ctrls: list[dict], i: int) -> str:
    c = next((c for c in ctrls if c["i"] == i), None)
    return (c["name"] or str(i)) if c else str(i)


def _pos(s: Session, i: int) -> tuple[float, float]:
    b = s.page.locator(f"[data-ek-audit='{i}']").bounding_box() or {"x": 0, "y": 0}
    return b["x"], b["y"]


def stage_semantic(spec: dict) -> StageResult:
    r = StageResult("semantic")
    r.add(*semantic_findings(spec))
    return r


def stage_motion(run: "Run") -> StageResult:
    """A frozen scene is a hard fail: it must change over its timeline or react to a param, and a timeline must start by itself."""
    r = StageResult("motion")
    s = run.session("desktop")
    if s.mount_error:
        return r
    duration = run.duration
    keys = {t: s.at(t) and s.state_key() for t in sorted({0.0, duration / 2, duration})}
    timeline_moves = len(set(keys.values())) > 1
    params = run.spec.get("params") or {}
    param_moves = False
    for name, p in params.items():
        s.at(0)
        s.call("p.setParam(arg[0], arg[1])", [name, p["min"]])
        low = s.state_key()
        s.call("p.setParam(arg[0], arg[1])", [name, p["max"]])
        param_moves = param_moves or low != s.state_key()
        s.call("p.setParam(arg[0], arg[1])", [name, p["value"]])
    r.measured["frames_differ"] = timeline_moves
    r.measured["param_moves_scene"] = param_moves
    if not timeline_moves and not param_moves:
        r.add(_fail("motion", "frozen-scene", f"the rendered scene is identical at t=0, t={duration / 2:g}s and t={duration:g}s and no slider changes it",
                    "make something move or respond: add a track (position/opacity) or steps that show/hide objects, or bind a slider param to an object"))
    if duration > 0:
        fresh = run.session("autoplay", fresh=True, autoplay=True)
        try:
            start_t = fresh.page.evaluate("window.__player.t")   # poll the playhead, never hash: hashing can outlast a short scene
            moved = False
            waited = 0.0
            while waited < AUTOPLAY_WINDOW_S and not moved:
                fresh.page.wait_for_timeout(int(AUTOPLAY_POLL_S * 1000))
                waited += AUTOPLAY_POLL_S
                moved = fresh.page.evaluate("window.__player.t") != start_t
            r.measured["autoplay_changed_within_s"] = round(waited, 2) if moved else None
            if not moved:
                r.add(_fail("motion", "no-autoplay", f"nothing changed in the first {AUTOPLAY_WINDOW_S:g}s after load (the scene looks frozen until the learner presses play)",
                            "call player.play() when the scene is ready (skip it only when prefers-reduced-motion is set)"))
        finally:
            fresh.close()
    return r


def stage_perf(run: "Run") -> StageResult:
    r = StageResult("perf")
    s = run.session("desktop")
    if s.mount_error:
        return r
    times = s.page.evaluate(JS_PERF, {"duration": run.duration, "count": PERF_SEEKS})
    p95 = sorted(times)[int(0.95 * (len(times) - 1))]
    r.measured = {"seek_p95_ms": round(p95, 1), "seek_max_ms": round(max(times), 1), "seek_median_ms": round(statistics.median(times), 1), "mount_ms": s.mount_ms}
    if p95 > SEEK_P95_MS:
        r.add(_fail("perf", "slow-frames", f"p95 seek/render cost is {p95:.0f}ms (budget {SEEK_P95_MS:.0f}ms)", "lower point counts, mesh resolution or the number of objects redrawn per seek", measured={"p95_ms": round(p95, 1)}, threshold={"max": SEEK_P95_MS}))
    elif max(times) > SEEK_MAX_MS:
        r.add(_fail("perf", "long-task", f"one seek blocked the page for {max(times):.0f}ms (limit {SEEK_MAX_MS:.0f}ms)", "avoid synchronous heavy work in seek; cache expensive geometry", measured={"max_ms": round(max(times), 1)}))
    return r


# ======================================================================================
# model-based stages (hooks only) and approval store
# ======================================================================================
def stage_judge(name: str, judge: Judge | None, payload: dict) -> StageResult:
    r = StageResult(name)
    if judge is None:
        r.status = "skipped"
        return r
    try:
        verdicts = judge(payload)
    except Exception as e:  # noqa: BLE001 - fail closed
        r.add(_fail(name, "judge-crash", f"judge raised {type(e).__name__}: {e}", "fix or replace the judge; a crashed judge counts as a failed gate"))
        return r
    if not isinstance(verdicts, list):
        r.add(_fail(name, "judge-malformed", "judge must return a list of {check, verdict, evidence}", "return structured verdicts"))
        return r
    for v in verdicts:
        verdict = v.get("verdict") if isinstance(v, dict) else None
        if verdict == "pass":
            continue
        why = "unsure verdicts route to a human" if verdict == "unsure" else "judge reported a defect"
        r.add(_fail(name, str(v.get("check", "judge")) if isinstance(v, dict) else "judge", f"{why}: {v.get('evidence', '') if isinstance(v, dict) else v}",
                    "address the cited evidence, then re-run the verifier", t=v.get("frame") if isinstance(v, dict) else None))
    return r


class ApprovalStore:
    """Content-hash keyed approval record (SQLite). Any edit to spec, engine or pipeline changes the hash."""

    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(str(path))
        self.db.execute("""CREATE TABLE IF NOT EXISTS scene_approvals (
            hash TEXT PRIMARY KEY, status TEXT NOT NULL, verdict TEXT NOT NULL, reviewer TEXT,
            pipeline_version TEXT NOT NULL, summary TEXT NOT NULL, updated_at TEXT NOT NULL)""")

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def record(self, report: dict) -> None:
        """Store a verification result as `candidate` (pass) or `quarantined` (fail). Never downgrades an approval of the same hash."""
        current = self.status(report["hash"])
        if current == "approved" and report["verdict"] == "pass":
            return
        status = "candidate" if report["verdict"] == "pass" else "quarantined"
        summary = json.dumps({s["stage"]: s["status"] for s in report["stages"]})
        self.db.execute("INSERT OR REPLACE INTO scene_approvals VALUES (?,?,?,?,?,?,?)",
                        (report["hash"], status, report["verdict"], None, PIPELINE_VERSION, summary, self._now()))
        self.db.commit()

    def approve(self, scene_hash: str, reviewer: str) -> None:
        row = self.db.execute("SELECT verdict FROM scene_approvals WHERE hash=?", (scene_hash,)).fetchone()
        if not row or row[0] != "pass":
            raise ValueError("only a scene whose verification passed can be approved")
        self.db.execute("UPDATE scene_approvals SET status='approved', reviewer=?, updated_at=? WHERE hash=?", (reviewer, self._now(), scene_hash))
        self.db.commit()

    def quarantine(self, scene_hash: str) -> None:
        self.db.execute("UPDATE scene_approvals SET status='quarantined', updated_at=? WHERE hash=?", (self._now(), scene_hash))
        self.db.commit()

    def status(self, scene_hash: str) -> str | None:
        row = self.db.execute("SELECT status FROM scene_approvals WHERE hash=?", (scene_hash,)).fetchone()
        return row[0] if row else None

    def is_approved(self, scene_hash: str) -> bool:
        return self.status(scene_hash) == "approved"


# ======================================================================================
# orchestration
# ======================================================================================
class Run:
    """Per-verification state: server, browser, cached sessions per viewport."""

    def __init__(self, spec: dict, browser, server: SceneServer, analyzer):
        self.spec, self.browser, self.server, self.analyzer = spec, browser, server, analyzer
        self.sessions: dict[str, Session] = {}
        self.frames: dict[str, list] = {}
        self.narration: list[str] = []
        d = spec.get("duration", 0)
        self.duration = float(d) if isinstance(d, (int, float)) else 0.0

    def session(self, name: str, fresh: bool = False, autoplay: bool = False) -> Session:
        if fresh:
            s = Session(self.browser, self.server, VIEWPORTS["desktop"], name, autoplay=autoplay)
            s.analyzer = self.analyzer
            return s
        if name not in self.sessions:
            vp = REFLOW_VIEWPORT if name == "reflow" else VIEWPORTS[name]
            s = Session(self.browser, self.server, vp, name, touch=name.startswith("phone"))
            s.analyzer = self.analyzer
            self.sessions[name] = s
            # a step-less scene has spec duration 0 but the engine still plays its intro, so trust the longer of the two
            if isinstance(s.player_duration, (int, float)) and s.player_duration > self.duration:
                self.duration = float(s.player_duration)
        return self.sessions[name]

    def rest_ts(self, s: Session) -> list[float]:
        d = s.page.evaluate("window.__player.duration")
        return rest_times(self.spec, float(d) if isinstance(d, (int, float)) and d == d else self.duration)

    def snap_height(self, s: Session) -> float:
        return s.snap()["height"]

    def close(self):
        for s in self.sessions.values():
            s.close()


def find_engine(engine_script: Path | str | None = None) -> Path:
    if engine_script:
        p = Path(engine_script)
        if not p.is_file():
            raise FileNotFoundError(f"engine script not found: {p}")
        return p
    for name in ENGINE_CANDIDATES:
        if (ENGINE_DIR / name).is_file():
            return ENGINE_DIR / name
    raise FileNotFoundError(f"no scene engine found in {ENGINE_DIR}; pass engine_script=")


STAGE_FUNCS = {"load": stage_load, "motion": stage_motion, "geometry": stage_geometry, "timeline": stage_timeline, "fuzz": stage_fuzz, "a11y": stage_a11y, "perf": stage_perf}


def verify_scene(spec, *, engine_script: Path | str | None = None, out_dir: Path | str | None = None, only: list[str] | None = None,
                 judges: dict[str, Judge] | None = None, store: ApprovalStore | None = None, browser=None) -> dict:
    """Run the pipeline and return a JSON-serialisable report. `only` limits the browser stages (lint/math always run)."""
    t_start = time.time()
    engine = find_engine(engine_script)
    stages: list[StageResult] = []

    def guarded(name: str, fn, *args) -> StageResult:
        t0 = time.time()
        try:
            res = fn(*args)
        except Exception as e:  # noqa: BLE001 - fail closed
            if os.environ.get("EKLAVYA_VERIFY_DEBUG"):
                raise
            res = StageResult(name)
            res.add(_fail(name, "verifier-crash", f"stage crashed: {type(e).__name__}: {str(e)[:200]}", "treat the scene as failed; fix the scene or report a verifier bug"))
        res.seconds = time.time() - t0
        return res

    lint = guarded("lint", stage_lint, spec)
    stages.append(lint)
    structural_ok = lint.status == "pass"
    stages.append(guarded("math", stage_math, spec) if isinstance(spec, dict) else StageResult("math"))
    stages.append(guarded("semantic", stage_semantic, spec) if isinstance(spec, dict) else StageResult("semantic"))
    wanted = [n for n in STAGE_FUNCS if only is None or n in only]
    judges = judges or {}
    own_browser = None
    run = None
    try:
        if structural_ok and wanted:
            from playwright.sync_api import sync_playwright
            pw = None
            if browser is None:
                pw = sync_playwright().start()
                own_browser = browser = pw.chromium.launch(channel="chrome", headless=True, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
            analyzer_ctx = browser.new_context()
            analyzer = analyzer_ctx.new_page()
            analyzer.goto("about:blank")
            try:
                with SceneServer(spec, engine) as server:
                    run = Run(spec, browser, server, analyzer)
                    try:
                        for name in wanted:
                            stages.append(guarded(name, STAGE_FUNCS[name], run))
                    finally:
                        run.close()
                    if "geometry" in wanted and out_dir:
                        _write_filmstrips(run, analyzer, Path(out_dir), stages)
            finally:
                analyzer_ctx.close()
        elif not structural_ok:
            for name in wanted:
                skipped = StageResult(name)
                skipped.status = "skipped"
                stages.append(skipped)
        payload = {"spec": spec, "narration": run.narration if run else [], "filmstrips": [str(p) for p in sorted(Path(out_dir).glob("filmstrip_*.png"))] if out_dir else []}
        for stage_name in ("outline", "vlm", "final"):
            stages.append(stage_judge(stage_name, judges.get(stage_name), payload))
    finally:
        if own_browser:
            own_browser.close()
            pw.stop()
    failed = [s.name for s in stages if s.status == "fail"]
    scene_hash = content_hash(spec if isinstance(spec, dict) else {}, engine)
    report = {
        "verdict": "fail" if failed else "pass",
        "failed_stages": failed,
        "hash": scene_hash,
        "pipeline_version": PIPELINE_VERSION,
        "model_stages_run": [s.name for s in stages if s.name in ("outline", "vlm", "final") and s.status != "skipped"],
        "seconds": round(time.time() - t_start, 1),
        "stages": [s.to_dict() for s in sorted(stages, key=lambda s: STAGE_ORDER.index(s.name))],
    }
    report["repair_hints"] = repair_hints(report)
    report["publishable"] = bool(store and report["verdict"] == "pass" and store.is_approved(scene_hash))
    if store:
        store.record(report)
        report["publishable"] = report["verdict"] == "pass" and store.is_approved(scene_hash)
    if out_dir:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.json").write_text(json.dumps(report, indent=2))
        (out / "repair_hints.txt").write_text("\n".join(report["repair_hints"]) + "\n")
    return report


def repair_hints(report: dict) -> list[str]:
    """Numbered, imperative fixes ordered by pipeline stage; written for a weak model to act on one by one."""
    hints, seen = [], set()
    for st in report["stages"]:
        for f in st["findings"]:
            if f["severity"] != "fail" or f["check"] == "skipped":
                continue
            where = f" at {f['viewport']}" if f["viewport"] else ""
            at = f" t={f['t']:g}s" if f["t"] is not None else ""
            line = f"[{f['stage']}/{f['check']}]{where}{at} {f['message']}. FIX: {f['hint']}"
            if line not in seen:
                seen.add(line)
                hints.append(line)
    return [f"{n}. {h}" for n, h in enumerate(hints, 1)]


def _write_filmstrips(run: Run, analyzer, out: Path, stages: list[StageResult]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, frames in run.frames.items():
        if frames:
            png = analyzer.evaluate(JS_FILMSTRIP, {"frames": frames, "cols": 3})
            (out / f"filmstrip_{name}.png").write_bytes(base64.b64decode(png))


# ======================================================================================
# CLI
# ======================================================================================
def cli_main(spec_path: Path, out: Path | None, engine: Path | None, only: list[str] | None, as_json: bool, store_path: Path | None) -> int:
    try:
        spec = json.loads(Path(spec_path).read_text())
    except (OSError, json.JSONDecodeError) as e:
        print(f"cannot read spec: {e}")
        return 2
    store = ApprovalStore(store_path) if store_path else None
    report = verify_scene(spec, engine_script=engine, out_dir=out, only=only, store=store)
    if as_json:
        print(json.dumps(report, indent=2))
    else:
        print(f"verdict: {report['verdict'].upper()}   hash: {report['hash'][:12]}   {report['seconds']}s")
        for st in report["stages"]:
            print(f"  {st['stage']:9} {st['status']:8} {len(st['findings'])} finding(s)")
        for h in report["repair_hints"]:
            print(h)
    return 0 if report["verdict"] == "pass" else 1
