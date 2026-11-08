# Scene engine

Interactive explainer scenes (sliders, steps, 3D orbit) from a small flat JSON spec. A model writes the spec, the server normalises it, the browser draws it.

## Pieces

| Piece | Where |
|---|---|
| Spec vocabulary, templates, normaliser, JSON Schema, cheatsheet | `src/eklavya/scene_spec.py` |
| Engine (`window.EkScene`) | `src/eklavya/static/scenes/engine.js` (+ `timeline.js`, `expr.js`, `view2d.js`, `view3d.js`, `scenes.css`) |
| Vendored 3D renderer (manim-web 0.41.0 + three 0.186.1, MIT) | `src/eklavya/static/scenes/vendor/` (pins and licences in its README) |
| Examples (one per template plus custom 2D/3D) | `data/scene_examples/*.json` |
| Tests | `tests/test_scene_spec.py`, `tests/test_scene_motion.py` |
| Authoring check (tool) | `check_scene` in `src/eklavya/tools.py`; rules in `src/eklavya/scene_verify_semantic.py` |

## Using it

- Chat or markdown artifacts: write a fenced block with the language `scene` and a JSON spec. `renderMd` leaves it alone and `hydrateScenes()` turns it into a live scene via `POST /api/scenes/normalise`. Bad specs show a short list of fixes instead.
- From JS: `EkScene.mount(containerEl, normalisedSpec)` returns a player with `seek(t)`, `play()`, `pause()`, `setParam(name, value)`, `step(n)`, `duration`, `sceneGraph()`, `errors`.
- Smallest spec: `{"template":"function_explorer","expr":"a*sin(b*x)"}`. Templates: function_explorer, vector_transform, distribution, neural_net_flow, attention_heatmap, graph_traversal, array_algorithm, loss_landscape_3d.
- Prompt text: `scene_spec.cheatsheet()` (under 1200 tokens). Schema: `scene_spec.json_schema()`.
- Preview: run the app and open `/static/scenes/preview.html#<example-name>`.

## Design notes

- A frame is a pure function of (spec, params, t). Steps fold into eased tweens, so seeking and replaying give identical pixels.
- 2D is DOM + SVG with automatic layout (authors never give pixel coordinates); math is KaTeX. 3D uses manim-web, loaded lazily. 3D objects are re-added in spec order after any rebuild so draw order is history-independent.
- Specs are data: no scripts, URLs or HTML are accepted, expressions go through a whitelisted parser (no `eval`), text is inserted as text.
- manim-web logs a harmless `THREE.Material: parameter 'emissive'` warning for dots.

## Not done

- Not wired into the artifact `kind` list (only markdown fences render scenes).
- Only Kimi has been evaluated (see `docs/SCENE_EVAL_RESULTS.md`); other models and a vision judge are untested.
- Overlap checking uses `sceneGraph()` boxes only; no automated pixel check.

## Chart-mistake prevention

- Bars: nominal categories are sorted largest first ("Other"/"Rest" last), with a warning. Time, ordered levels
  and `frames` (algorithm) bars keep the author's order; declare `axis_kind` (nominal|ordinal|temporal|positional)
  or `"sort":"as_given"`, otherwise the kind is inferred from the labels. Step `focus` refs like `b.3` follow the
  bar through the sort.
- Bars always start at zero; displayed values come from the data (`unit` is appended); `ylabel`/`unit` are shown.
- Top-level `xlabel`/`ylabel` (and `zlabel` in 3D) title the axes, defaulting to x/y/z. 3D axes show tick numbers
  in data units; the default 3D camera distance stays 11 with a taller (5-unit) surface.
- `cheatsheet()` carries six plain-word chart rules. Example: `data/scene_examples/15_bar_nominal.json`.

## Motion, autoplay and the `scene` artifact

- **Autoplay is opt-in**: `EkScene.mount(el, spec, {autoplay: true})`. `mountRaw`, `hydrate` and `preview.html` pass it; plain `mount(el, spec)` does not, so the verifier and tests see a settled scene (step 1 entered, intro finished). `preview.html?still#<name>` disables it. Reduced motion disables autoplay and shortens the intro.
- **Intro**: `state.intro` eases 0..1 over `INTRO = 1.6s` alongside step 1 and drives growth (vectors from the tail, bars up, edges drawn on, table heat, 3D camera easing in). Rendering stays a pure function of (spec, params, t).
- **Autoplay arming**: starts when the scene is 35% visible (IntersectionObserver), shows a one-line hint pill (drag / slider / press play) beside the title, outside the stage so it never changes the drawing's pixels, until first interaction, and the play button becomes a replay icon at the end.
- **Slider input** glides over 260ms and briefly highlights objects that mention the param; programmatic `setParam` is immediate.
- **3D idle spin** only runs while autoplaying; it is not part of the pure state.
- **Bars** swap by permutation matching with a hop-over lift. **Graphs** support node `activation` (0..1), edge `strength` (-1..1) and `layer_labels`; `neural_net_flow` runs a real forward pass.
- **3D camera is fit to the stage.** `fitDistance` zooms so the footprint (surface box, or the six axis tips) fills ~92% of the host at every azimuth, so the idle spin never zooms. Default elevation is phi 1.0 (~33 deg).
- **Surface frame:** a floor grid under the mesh and a gold rim around its edge; z extent is 3.6 world units. 3D scenes use the `ek-sideover` layout (the side card floats over the stage corner instead of shrinking it).
- **Default loss** is a bowl with mild ripples (`0.15*x^2 + 0.25*y^2 + 0.08*sin(1.5*x)*sin(1.5*y)`), descent starting at [-2.4, -1.8] so the trail is on the far wall, not hidden by the near rim.
- **Artifact kind `scene`**: the tutor emits a ```scene fence; the library renders it via `EkScene.mountRaw`. `prompts.SCENE_GUIDE` (with the cheatsheet) teaches the model.
- **Checks**: `tests/test_scene_motion.py` (Playwright, skipped without a browser) fails if any example is identical at seek(0)/mid/end. `scripts/scene_eval.py` runs N prompts through a model and reports parse/valid/verified rates.

## Label placement (2D)
Labels are measured after the drawing is in the DOM and placed one by one in reading order: given spot, +-17 px, flipped side, then rings out to
120 px, taking the first spot that avoids other labels, point/curve marks and another object's edge (sitting wholly inside a shape is fine). Labels
within 6 px of each other's baseline are snapped to one baseline when that causes no new clash. Text over 28 characters is cut with an ellipsis and keeps
the full text as a tooltip; label colour is lightened until it reaches 4.5:1 on the dark stage.

## Final engine behaviour (3D, rendering, seek)

- **3D pan is off** (`enablePan = false`): left, right and shift drags only rotate/zoom, so the scene cannot be dragged off its labels. Axis labels
  are DOM overlays and are re-projected on every camera change (drag, idle spin, intro), so they follow the shapes. `test_3d_labels_follow_shapes_and_pan_is_off`
  checks both.
- **Flat background**: `.ek-scene` is a solid `#0d1226`, not a gradient, so identical frames hash identically and the stage contrast is the same everywhere.
- **Whole-pixel 3D labels**: `.ek-3dlabel` positions are rounded to integer pixels and carry no `transform`, so a label does not sit on a half pixel
  and re-rasterise differently between visits.
- **`seek(t)` is a hard reset of transient state**: it lands running tweens, clears the tween and hot-param tables, and clears animated overrides
  (slider glide, idle spin). A frame after `seek` therefore depends only on (spec, params, t). `setParam` also cancels any glide on that param.
- **Axis autoscale for arrows-only 3D** (vectors and points, no surface): the axes are sized to the data (`dataReach`), with ticks in data units, and the
  camera distance is fitted to the axes. Height is fitted at the authored view; width is also fitted over the intro swing so nothing clips on a phone.
  Surface scenes keep their fixed frame and fit.
- **Focus outline**: the 3D host has `:focus-visible { outline-offset: -4px }` so the outline stays inside the stage.
- Label placement is described in the next section. A tick-collision pass drops axis tick labels that would overlap, and 3D labels are clamped to the stage.

## `check_scene` (authoring check)

The tutor calls `check_scene(spec_json)` before emitting a ```scene fence. It returns JSON `{ok, errors, warnings, repair_hints, normalised_spec}`:
normaliser errors plus the semantic rules of `scene_verify_semantic.py`. A rule of severity fail becomes an error (blocks, at most 3 repair rounds); warn
becomes a warning (advice). Rules, with check ids:
- Bars: `bar-sort` (nominal not sorted; `bar-sort-pinned` warns for `sort:"as_given"`), `bar-labels-count`, `bar-bad-value`, `bar-duplicate-label`, `bar-too-many` (warn),
  `bar-no-ylabel`/`bar-no-unit` (warn), `bar-negative`/`bar-dynamic-range` (warn), `temporal-order`, `claim-vs-data`, `unsourced-number` (warn).
- Axes and params: `axis-placeholder-label` (warn), `inferred-slider` (fail for a likely typo), `inferred-slider-undeclared` (warn).
- Series: `series-unlabelled`, `series-duplicate-label`, `too-many-colours` (warn above the soft limit, fail above the hard limit), `plot-bad-domain`, `plot-domain-short`.
- **`cvd-unsafe`**: two plot/line series with different dash state whose colours are closer than Lab distance 25 under any colour-blind simulation
  (Machado et al. 2009 matrices). A shared colour is treated as deliberate and a differing dash pattern as a legitimate separator. It is a fail when either
  series has no direct label and a warn when both are labelled.
- Tables: `table-ragged`, `table-header-count`, `table-rowlabel-count`, `heat-non-numeric`.
- Never allowed: `dual-axis`, `bad-colormap` (e.g. rainbow), `3d-decoration` (3D bars or pies).

## Known limit: 2D pixel-exact hashing

On a loaded machine the 2D examples 02, 03 and 05 can fail the verifier's exact-hash checks (`nondeterministic-seek`, `step-back-mismatch`, `irreversible`)
at desktop width even though the DOM and SVG are identical between the two frames. The diff is Chrome raster noise: 1/255 levels at stroke crossings, and
a few rounded-corner anti-aliasing pixels of the bordered panels (9 px in the worst capture). I measured 02: 1/5 pass, 03: 2/5, 05: 5/5 in five serial runs at
load 8-18. Opaque panel backgrounds, `will-change` on panels and `crispEdges` on gridlines did not remove it. The proposed fix is a small pixel tolerance in the
verifier's 2D comparison.
