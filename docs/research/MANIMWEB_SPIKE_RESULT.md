# manim-web spike result

Spike dir: `/Users/govindmittal/datascience-setup/_eklavya_spike_manimweb/` (throwaway). Run 2026-11-07: manim-web 0.41.0 (npm, MIT), three 0.186.1, KaTeX 0.19.1, headless Chrome (channel="chrome", SwiftShader WebGL) via Playwright.
Code: `work/engine.js` (spec -> mobjects adapter, ~110 lines), `work/spec2d.json`, `work/spec3d.json`, `run_spike.py` (all assertions), `result.json` (raw output), screenshots in `shots/`.

## Verdict: GO, with conditions

manim-web is a usable *renderer* (mobjects, axes, graphs, KaTeX, 3D, three.js camera). It is NOT usable as the *time model*: its `scene.play()` is imperative. We drive time ourselves (`state = f(spec, params, t)`) and use manim-web only to build and draw mobjects. That works and is deterministic.

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Axes + graph a*sin(bx) + slider param + KaTeX label; scrub determinism | PASS | Screenshot SHA-256 identical at t=1.5 first / after scrub back to 0 / after 5 random scrubs / after fresh page reload; t=3.0 identical after forward scrub; different t gives different hash. `shots/2d_t1.5.png`, `2d_t3.0.png`, `2d_t0.png` |
| 2 | Slider re-evaluates scene live | PASS | a=1 -> 2.5 -> 1: hash changes, then returns to the original hash exactly. `shots/2d_slider_a2.5.png`, `2d_a3.png`. Per-render cost ~6 ms (2D), ~4 ms (3D) |
| 3 | 3D surface + vectors + orbit camera | PASS | z=a*sin(x)cos(y) Surface3D, ThreeDAxes, Arrow3D. Camera theta is a track of t: t=0/3/6 distinct, t=3 and t=0 repeat identically. Mouse-drag orbit changes view (phi/theta read back). `shots/3d_t0/t3/t6.png`, `3d_after_orbit_drag.png` |
| 4 | Scene-graph / bounding boxes at t | PASS | Every object: `getBounds()` world AABB + 8 corners projected through the camera to screen px + `onScreen` flag, for 2D and 3D (`engine.sceneGraph()`, output in `result.json`). Boxes follow params (graph bbox grows when a 1 -> 3). Caveat: it is an AABB, so rotated or thin objects (arrows, curves) give loose boxes; overlap checks should be conservative-then-pixel-confirm (the pipeline doc's pixel pass). |
| 5 | Size / load / vendoring / risk | PASS w/ notes | See below |
| 6 | JSON spec -> engine adapter | PASS | 8 object types working: axes, graph, dot (rides graph at param x), vector2d, label (KaTeX), axes3d, surface, arrow3d. Params + keyframe tracks (linear) + camera track. Expression whitelist rejects unknown identifiers (`fetch`, `constructor...`) and unknown object types with clear errors, which suits an agent repair loop. |

## Item 5 details

- Bundle: `manim-web.browser.js` 2.84 MB raw (~655 KB gz) + `three.core` 476 KB (~108 KB gz) + KaTeX CSS/fonts ~100 KB. Core path is about 3.4 MB raw, ~0.9 MB gz. The package dist is 25 MB / 1033 files because of optional lazy chunks (MathJax 12 MB, jspdf, lottie, html2canvas, typst peer deps). Vendor only what is loaded: `manim-web.browser.js`, `rolldown-runtime*.js`, `three.core*.js` plus lazy chunks you use (html2canvas ~240 KB for the KaTeX label path, observed in requests list). Ship the rest only if needed.
- Load time (localhost, headless, SwiftShader): ~0.6 s warm to first rendered frame; ~4.6 s on a cold browser's first page (GPU-process startup, one-off).
- LaTeX: README says KaTeX, but `MathTex` defaults to a MathJax SVG path that pulls a 12 MB chunk. `MathTexImage({renderer:'katex'})` uses KaTeX only (no MathJax request, verified). Use the KaTeX renderer; it rasterises to a texture, so labels are not morphable glyph paths. Fine for us.
- CDN vs vendored: vendoring works. By default KaTeX CSS/fonts load from cdn.jsdelivr; `setKatexStylesheetUrl(localUrl)` plus copied `katex/fonts` gives zero external requests (verified, `check_local.py`). Vendoring into `src/eklavya/static/vendor/` is feasible as plain static files, no build step needed (the browser ESM bundle is served as-is).
- License: manim-web MIT, three MIT, katex MIT. Transitive set is MIT/ISC/Apache-2.0/BSD/0BSD/BlueOak; `dompurify` is MPL-2.0 OR Apache-2.0 (pick Apache), `rgbcolor` is "see license in FEEL-FREE.md" (permissive, via optional export/jspdf path; skip by not vendoring that chunk). Include LICENSE files with the vendor dir.
- Maintainer risk: GitHub shows 511 stars, 37 forks, 0 open issues, created 2026-01-29, 69 npm releases (0.2.0 on 2026-02-11 to 0.41.0 on 2026-11-04), last push 2026-11-04, ~15k npm downloads/month. In the last month: 63 commits by the main author (maloyan), 18 daniyal-sh, 5 youth-civic-engagement, 2 Wizorx, 12 dependabot. All-time: maloyan 688, dependabot 180, rambip 77. So one dominant maintainer plus 2-3 recurring contributors, very high cadence, author says it was largely agent-ported. Bus factor is about 1. Mitigation: pin 0.41.0, vendor it, wrap it behind our adapter so only ~15 constructor calls touch the library.

## Issues found (all fixable)

1. **Draw order is history-dependent.** Scene assigns increasing render order on `add()`; rebuilding one object changed pixel output vs a fresh build (first slider restore hash mismatched). Fixed in `engine.js` by re-adding all objects in spec order after any rebuild; then restore was bit-exact. Keep this rule in the real engine.
2. `MathTex` has no `setLatex`; labels are rebuilt when a parameter in their text changes (cheap).
3. Axes number labels were not drawn in my 2D scene (ticks only); labeled ticks need MathTex/Text per tick or a custom label layer. Not investigated further.
4. Not tested: manim-web's own mp4/WebCodecs export, the built-in Player scrub UI, `Draggable/Hoverable` interaction logging, and axes number labels. Export can also be done by stepping `renderAt(t)` and capturing frames (proved by the deterministic screenshots).
5. Pixel hashes were stable on one machine with SwiftShader; cross-GPU pixel equality is not claimed. For CI use the same headless config.
6. In-page orbit drag sets the camera outside the t-track; the spike leaves it as a user override with no reset button (`userCamera` flag unused). Real engine needs "camera = track(t) unless user orbited".

## Recommended next step

Proceed with plan option 1 (thin layer on manim-web). Engine core stays a pure `renderAt(spec, params, t)` plus `sceneGraph()`; the adapter has ~15 manim-web touch points. Timebox a second pass on: axes labels, text/Text objects, step/segment model, mp4 export, and the screen-box overlap checker.

## Fallback if this later fails (no-go path)

Custom engine keeping the same JSON spec and `renderAt(t)` / `sceneGraph()` contract: Canvas2D or SVG for 2D (axes, graph sampling, arrows, dots, KaTeX via DOM or foreignObject) + three.js for 3D (Surface via BufferGeometry, ArrowHelper, OrbitControls). The spec, validator, expression whitelist, track interpolation and scene-graph extraction in `engine.js` are already library-independent and carry over. Estimate 6-10 weeks for parity with the landscape doc's custom option, but reduced since `engine.js` already encodes the contract.

## Weak-model authoring (added after the main spike)

Question: can a Haiku-class or weaker model author good scenes? Answer: yes by construction, and manim-web supports it cleanly because it is only the renderer. The simplicity lives in a separate layer that compiles to the engine spec: `work/simple.js` (~190 lines) + `work/expr.js`. Cases are in `simple_cases/*.txt`, driver `run_simple.py`, screenshots `shots/simple_*.png`. Not tested with real weak models (only hand-written sloppy inputs); that is the next evaluation.

**(a) Tiny flat vocabulary, no coordinates.** Authors write either a template or a flat `scene` list. Objects: `graph`, `vector`, `shape`, `text`, `equation`, `surface`, `slider`, `step` (compiled: graph, vector, surface, slider, step; `shape`/`text`/`equation` exist in the engine but are not yet wired from the flat vocabulary). Everything else is derived: parameters are inferred from the expression (`a*sin(b*x)` gives sliders a and b with ranges around 1), axis ranges are fitted by sampling the function at slider extremes so axes stay fixed while sliders move, the equation label is auto-generated as KaTeX, the camera is auto-orbited in 3D, z is auto-scaled to fit.
**(b) Lenient parsing, repairable errors.** Handles code fences and prose around JSON, single quotes, unquoted keys, trailing commas, comments, Python True/None; key aliases (`function`/`f`/`expr`/`equation` for `fn`, `sliders` for `params`); math written like a human (`y = 2a sin(b x)`, `x**2`, `Math.sin`, `ln`, `π`, implicit multiplication). Misspelled templates/objects get "Did you mean ..." and an allowed list; an unknown template with a usable `fn` falls back to inference with a warning instead of failing. Errors are numbered, say what was wrong, and say what is allowed. Verified outputs: `fn: "sin(x" cannot be parsed ... Use only x, parameter names, sin cos ...`; `Unknown object "grph" ... Did you mean "graph"?`; `unknown name "alert"` (no code execution, only the whitelist). Compile is pure and runs in node too, so the server can validate and return the error text to the model for a retry before the learner sees anything.
**(c) One-line templates.** `function_explorer` {fn}, `vector_transform` {matrix, vector}, `surface_explorer` {fn}. Minimal valid scene: `{"template":"function_explorer","fn":"a*sin(b*x)"}`. Optional `title` and `steps:[text | {text, set:{a:2}}]` give a narrated sequence (caption per step, params move with smoothstep easing between steps).

**Explainer feel.** Defaults give: curve draw-on reveal (0-1.5 s), a parameter sweep so something moves when no steps are given, matrix morph from identity to the target, smoothstep easing, 3D orbit with a surface, and captions that are fixed in the camera frame (a first version rendered the 3D caption as a rotating world object; fixed with `addFixedInFrameMobjects`). Auto-layout: labels/captions are clamped inside the frame after render, which fixed a real clipped 2-row matrix label the sceneGraph check had flagged. Final check: in all 5 valid test scenes at 2-4 times each, zero off-screen objects, zero text-vs-text overlaps, and every sampled time gives a distinct frame; invalid spec returns the error above.

**Limits and honest gaps.**
- Visual polish is decent, not yet "3Blue1Brown": 2D axes have ticks but no numbers, the 3D surface is small at default distance 17 and the 3D scene has dark empty margins, no lighting/colour-by-height. Needs a design pass (number labels, tick text, colour ramps).
- `sceneGraph` boxes for text are padded texture quads (a label box was ~3x taller than its glyphs), so overlap checks must be confirmed by pixels.
- Template count is intentionally small; new scene families (probability, geometry construction, calculus area) each need a compiler function (~30 lines). The flat vocabulary is only partially wired.
- Parameter inference treats any non-function identifier as a slider, so a typo like `amplitde` silently becomes a new slider instead of an error. Mitigation: the compile warning should list the inferred parameters so the model sees them.
- No measurement yet of how often Haiku 5.5 or Chinese models produce a valid spec first try; build a 30-prompt eval with this compiler as the validator before locking the vocabulary.
