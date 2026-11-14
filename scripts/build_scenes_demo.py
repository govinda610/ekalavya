"""Build a static, server-free demo bundle of the scene engine (for a blog / GitHub Pages).

    .venv/bin/python scripts/build_scenes_demo.py [-o dist/scenes-demo]

Specs are normalised offline with scene_spec.normalise_scene, so the page never calls /api/.
The engine files are copied as-is (export.js, the MP4 export UI, is not shipped).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from eklavya.scene_spec import normalise_scene  # noqa: E402

STATIC = ROOT / "src" / "eklavya" / "static"
EXAMPLES = ROOT / "data" / "scene_examples"
MEDIA = ROOT / "docs" / "media" / "scenes"
ENGINE_FILES = ["engine.js", "view2d.js", "view3d.js", "timeline.js", "expr.js", "scenes.css"]

# id, poster file, heading, blurb, alt text for the still image
SCENES = [
    ("17_merge_sort", "17_merge_sort_poster.png", "Merge sort",
     "An 8-element array is split, sorted and merged. Play it, or step through with the arrow keys.",
     "Still frame of the merge sort scene: bars of different heights being split and merged."),
    ("05_attention", "05_attention_poster.png", "Self-attention",
     "How each token's attention weights are computed and used to mix the other tokens' values.",
     "Still frame of the attention scene: tokens with weighted connections between them."),
    ("08_loss_landscape", "08_loss_landscape_poster.png", "Gradient descent on a loss landscape",
     "A 3D loss surface with a descent path. Drag to rotate, and use the slider to change the learning rate.",
     "Still frame of a 3D loss surface with a path descending towards the minimum."),
    ("12_surface_slider", "12_surface_slider_still.png", "A surface you can reshape",
     "A 3D surface driven by a slider. Drag to rotate; move the slider and the surface updates live.",
     "Still frame of a 3D surface plot."),
]

INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Scene engine demo</title>
<link rel="stylesheet" href="demo.css">
</head>
<body>
<main id="top">
<header class="page-head">
<h1>Scene engine demo</h1>
<p>Four small interactive scenes. Each one loads only when you scroll to it. No server, no network calls.</p>
</header>
%(sections)s
</main>
<script type="module" src="demo.js"></script>
</body>
</html>
"""

SECTION = """<section class="demo-section" aria-labelledby="h-%(id)s">
<h2 id="h-%(id)s">%(title)s</h2>
<p>%(blurb)s</p>
<div class="ek-demo" data-spec="data/%(id)s.json" data-poster="posters/%(poster)s" data-alt="%(alt)s" data-title="%(title)s"></div>
</section>"""

# Plain CSS: system fonts only, so nothing is fetched from the web.
DEMO_CSS = """\
:root { color-scheme: dark; }
body { margin: 0; background: #0a0d1c; color: #e8dcc0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; line-height: 1.55; }
main { max-width: 980px; margin: 0 auto; padding: 24px 16px 64px; }
h1 { font-size: 1.6rem; margin: 0 0 4px; color: #f7d98a; }
h2 { font-size: 1.15rem; margin: 40px 0 4px; color: #f7d98a; }
p { margin: 0 0 8px; color: #b9bdd0; }
.ek-demo { min-height: 520px; }
.ek-demo .ek-scene { margin: 12px 0; }
.ek-demo-still { position: relative; margin: 12px 0; border: 1px solid rgba(231, 182, 75, .22); border-radius: 12px;
  overflow: hidden; background: #0d1226; }
.ek-demo-still img { display: block; width: 100%; height: auto; aspect-ratio: 16 / 9; }
.ek-demo-play { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); padding: 10px 22px;
  font: inherit; font-weight: 700; color: #0a0d1c; background: #e7b64b; border: 0; border-radius: 999px; cursor: pointer; }
.ek-demo-play:hover { background: #f7d98a; }
.ek-demo-play:focus-visible { outline: 3px solid #f7d98a; outline-offset: 3px; }
.ek-demo-loading { padding: 24px; color: #9aa0b4; }
body.embed main { padding: 0; max-width: none; }
body.embed .page-head, body.embed .demo-section > h2, body.embed .demo-section > p { display: none; }
body.embed .demo-section { margin: 0; }
body.embed .ek-scene { margin: 0; max-width: none; }
"""

# Mounts each .ek-demo when it nears the viewport (IntersectionObserver). The engine is loaded on first use;
# three.js / manim-web load only when a 3D scene mounts (the engine imports them lazily). With
# prefers-reduced-motion the still image and a Play button are shown instead, and nothing mounts until pressed.
DEMO_JS = """\
// Lazy mounting for the Ekalavya scene engine. Usage: <div class="ek-demo" data-spec="data/x.json"
// data-poster="posters/x.png" data-alt="..." data-title="..."></div>, then <script type="module" src="demo.js">.
const here = new URL('.', import.meta.url);
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
let enginePromise = null;
const loadEngine = () => (enginePromise ??= import(new URL('scenes/engine.js', here).href).then(() => window.EkScene));

async function mount(el) {
  if (el.dataset.mounted) return;
  el.dataset.mounted = '1';
  el.replaceChildren(Object.assign(document.createElement('div'), { className: 'ek-demo-loading', textContent: 'Loading scene...', role: 'status' }));
  try {
    const [engine, spec] = await Promise.all([
      loadEngine(),
      fetch(new URL(el.dataset.spec, location.href)).then((r) => { if (!r.ok) throw new Error(`spec ${r.status}`); return r.json(); }),
    ]);
    const host = document.createElement('div');
    el.replaceChildren(host);
    engine.mount(host, spec, { autoplay: true });
  } catch (e) {
    el.textContent = `This scene could not be loaded: ${e.message}`;
    console.error(e);
  }
}

function showStill(el) {
  const box = document.createElement('div');
  box.className = 'ek-demo-still';
  const img = Object.assign(document.createElement('img'), { src: el.dataset.poster, alt: el.dataset.alt || el.dataset.title || '', loading: 'lazy', width: 1280, height: 720 });
  const btn = Object.assign(document.createElement('button'), { type: 'button', className: 'ek-demo-play', textContent: 'Play' });
  btn.setAttribute('aria-label', `Play scene: ${el.dataset.title || 'scene'}`);
  btn.addEventListener('click', () => { mount(el).then(() => el.querySelector('[tabindex]')?.focus()); });
  box.append(img, btn);
  el.replaceChildren(box);
}

const demos = [...document.querySelectorAll('.ek-demo')];
if (new URLSearchParams(location.search).has('embed')) document.body.classList.add('embed');
const only = new URLSearchParams(location.search).get('scene');
if (only) for (const d of demos) if (!d.dataset.spec.includes(only)) d.closest('section')?.remove();

const live = demos.filter((d) => d.isConnected);
if (reduced) {
  live.forEach(showStill);
} else {
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) if (e.isIntersecting) { io.unobserve(e.target); mount(e.target); }
  }, { rootMargin: '150px 0px' });
  live.forEach((d) => io.observe(d));
}
"""

README = """Ekalavya scene engine: static demo bundle
==========================================

Four interactive scenes (merge sort, self-attention, a 3D loss landscape, a 3D slider surface)
pre-normalised to JSON, so no server or API is needed. Everything is local: no CDN, no web fonts,
no analytics.

Contents
  index.html        demo page with all four scenes
  demo.js, demo.css loader (lazy mounting, reduced-motion stills) and page styles
  scenes/           the engine (engine.js, view2d.js, view3d.js, timeline.js, expr.js, scenes.css, vendor/)
  katex/            KaTeX (css, js, woff2 fonts) used by the engine for maths
  data/             the pre-normalised scene specs (*.json)
  posters/          still images shown when the visitor prefers reduced motion
  The MP4 export button is not included (it needs a server).

Serving
  The engine uses ES modules, which browsers block on file:// URLs. Open it through any static
  server, for example:   python -m http.server    (run inside this folder)
  GitHub Pages and any other static host work as-is.

Embedding in a blog post
  Option 1: iframe (simplest, fully isolated). Copy this folder to your site, e.g. /scenes-demo/, then:

    <iframe src="/scenes-demo/index.html?embed&scene=05_attention"
            title="Interactive self-attention scene" loading="lazy"
            style="width:100%;height:640px;border:0" allowfullscreen></iframe>

  ?embed hides the page heading. ?scene=<id> shows one scene (17_merge_sort, 05_attention,
  08_loss_landscape, 12_surface_slider). 3D scenes need about 640px of height.

  Option 2: direct include (scene lives in the blog page itself). The scene's styles are scoped
  to .ek-scene; the loader only needs these lines, with paths adjusted to where you copied the folder:

    <link rel="stylesheet" href="/scenes-demo/demo.css">   <!-- optional: stills + page styling -->
    <div class="ek-demo" data-spec="/scenes-demo/data/08_loss_landscape.json"
         data-poster="/scenes-demo/posters/08_loss_landscape_poster.png"
         data-alt="Still frame of a 3D loss surface" data-title="Loss landscape"></div>
    <script type="module" src="/scenes-demo/demo.js"></script>

  demo.js finds every .ek-demo on the page. Engine, KaTeX and vendor files are located relative to
  demo.js, so keep the folder structure intact. Note demo.css sets a dark page background on body;
  drop that file (or edit it) if you do not want that in a blog theme.

Behaviour
  - A scene is fetched and mounted only when it is within about 150px of the viewport.
  - three.js (inside the manim-web bundle) is downloaded only when a 3D scene mounts.
  - With prefers-reduced-motion: reduce, a still image and a Play button are shown; nothing animates
    until the visitor presses Play.
  - Each scene is keyboard operable: Tab to the scene, then Space (play/pause) and the arrow keys (step).

Rebuild
  .venv/bin/python scripts/build_scenes_demo.py   (from the repository root)

Third-party code bundled (licence texts are in scenes/vendor/LICENSE-*)
  manim-web 0.41.0   MIT   Copyright (c) 2025 Narek Maloyan   scenes/vendor/manim-web.browser.js, rolldown-runtime-*.js
  three.js 0.186.1   MIT   Copyright (c) 2010-2026 three.js authors   scenes/vendor/three.core-*.js
  KaTeX 0.16.11      MIT   Copyright (c) 2013-2020 Khan Academy and other contributors   katex/
The manim-web bundle contains strings with CDN addresses for optional features (MathJax, GIF export, ...).
Those code paths are not used by these scenes, and the demo makes no requests to them.
"""


def build(out: Path) -> list[str]:
    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    (out / "posters").mkdir()
    (out / "scenes").mkdir()
    warnings: list[str] = []

    sections = []
    for sid, poster, title, blurb, alt in SCENES:
        raw = json.loads((EXAMPLES / f"{sid}.json").read_text())
        spec, warns = normalise_scene(raw)
        warnings += [f"{sid}: {w}" for w in warns]
        (out / "data" / f"{sid}.json").write_text(json.dumps(spec, separators=(",", ":")))
        shutil.copy(MEDIA / poster, out / "posters" / poster)
        sections.append(SECTION % {"id": sid, "title": title, "blurb": blurb, "poster": poster, "alt": alt})

    for name in ENGINE_FILES:
        shutil.copy(STATIC / "scenes" / name, out / "scenes" / name)
    shutil.copytree(STATIC / "scenes" / "vendor", out / "scenes" / "vendor")
    (out / "katex" / "fonts").mkdir(parents=True)
    for name in ("katex.min.css", "katex.min.js"):
        shutil.copy(STATIC / "katex" / name, out / "katex" / name)
    for font in (STATIC / "katex" / "fonts").glob("*.woff2"):   # woff2 is enough for every current browser
        shutil.copy(font, out / "katex" / "fonts" / font.name)

    (out / "index.html").write_text(INDEX_HTML % {"sections": "\n".join(sections)})
    (out / "demo.css").write_text(DEMO_CSS)
    (out / "demo.js").write_text(DEMO_JS)
    (out / "README.txt").write_text(README)
    return warnings


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("-o", "--out", type=Path, default=ROOT / "dist" / "scenes-demo")
    out = parser.parse_args().out
    for w in build(out):
        print("warning:", w)
    print(f"built {out}")


if __name__ == "__main__":
    main()
