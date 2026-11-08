# Scene verifier

Deterministic gate for generated interactive scenes. Implements stages 0-8 of `docs/research/SCENE_VERIFICATION_PIPELINE.md` (stage numbering below is the code's), plus plug-in points for the model-based stages and a content-hash approval store. It fails closed: a stage that crashes counts as failed, and an unreadable engine, spec or browser is a failure, not a pass.

Code: `src/eklavya/scene_verify.py` (browser stages, report, approval store), `src/eklavya/scene_verify_checks.py` (pure geometry/contrast checks, no browser). Tests: `tests/test_scene_verify.py`, fixtures in `tests/scene_fixtures/` (mock engine, 11 golden specs, 38 mutations).

## Usage

```
python -m eklavya scene-verify spec.json --out report_dir [--engine path/to/engine.js] [--only geometry,fuzz] [--json] [--store approvals.db]
```

Exit code 0 = pass, 1 = fail, 2 = bad usage. Python: `verify_scene(spec, engine_script=None, out_dir=None, only=None, judges=None, store=None)` returns a dict with `verdict`, `failed_stages`, `hash`, `stages` (pass/fail, measured values per check), `repair_hints` and `publishable`. `--only` limits the browser stages (lint and math always run). Without `--engine` it uses `src/eklavya/static/scenes/engine.js`. Needs Playwright for Python and Chrome (`channel="chrome"`, software GL args).

`out_dir` receives `report.json` and an annotated filmstrip PNG per viewport (numbered boxes, red = failing item). `repair_hints` are short numbered lines `[stage/check] what is wrong. FIX: what to change`, with concrete numbers (e.g. "move 'x' up by 14px"), written for a weak LLM to act on. Set `EKLAVYA_VERIFY_DEBUG=1` to raise stage exceptions instead of reporting them.

## Engine contract

The verifier serves a host page and calls `window.EkScene.mount(container, spec, opts)` (plain `mount` stays static; `{autoplay:true}` is passed only by the motion stage's fresh-session autoplay check); if the result has a `ready` promise it is awaited. Used: `seek(t)`, `setParam(name, v)`, `step(n)`, `play/pause`, `duration`, `errors[]`, and `sceneGraph()` returning `[{id, kind, text?, box:{x,y,w,h}, z, visible}]` in container-relative CSS px. The container must carry `data-ek-scene`. The drawing area is `[data-ek-stage]` or `.ek-stage` if present, otherwise the container; frame comparison uses only that element, so a slider thumb moving is not a "scene change". The player must also expose `t` (the playhead), which the autoplay check polls.

Optional per-object fields in `sceneGraph()` (read from the spec when the engine omits them): `fontSize`, `behindCamera`, `labels` (target id), `contains`, `annotates`, `offscreenOk`, `opaque`. An id `g.A` is treated as a part of `g`.

## Stages and thresholds

All thresholds are named constants at the top of the two modules.

| Stage | Checks |
|---|---|
| lint | ids unique, references (`labels/annotates/contains/on/target`, step `show/hide/focus`) exist, params numeric with min < value < max, step shape, no external URL/script/eval, size <= `MAX_SPEC_BYTES`, duration <= `MAX_DURATION_S` |
| math | expressions parse against a whitelist (sympy), are finite over the param ranges, and meet `checks` expectations in the spec |
| semantic | no browser; rules on the normalised spec in `scene_verify_semantic.py` (see below) |
| motion | hard fail `frozen-scene` when the stage pixels and scene graph are identical at t=0, mid and end and no slider changes them; hard fail `no-autoplay` when a scene with a timeline shows no playhead movement (`player.t`) within `AUTOPLAY_WINDOW_S` (3 s) of load with no calls made; it polls `t` and never takes a screenshot, because hashing can outlast a short scene. Declared sliders and steps that change nothing are caught by fuzz `dead-slider` and timeline `noop-step`. Other stages pause the player first and drive time with `seek()` |
| load | mount without console errors or `errors[]`; mount <= `LOAD_BUDGET_MS` (3000; `LOAD_BUDGET_3D_MS` 8000 for 3D); no external requests |
| geometry | at 4 viewports (`VIEWPORTS`) and sampled times: overlap (text/text > 10%, text/shape > 30% of the smaller box, intent allowlist via contains/annotates/labels, hidden-behind-opaque), off-viewport (`BOUNDS_TOL_PX`), min font `MIN_FONT_PX` 12, WCAG contrast 4.5 (3 large) measured on pixels, label proximity (`PROXIMITY_FRAC` 8% of the short side, nearer rival is a fail), row alignment (`ROW_TOL_PX`, 1-6 px near-miss band), spacing CV <= 0.10, symmetry IoU >= 0.90, visible text <= `MAX_VISIBLE_TEXT`, text fit (scrollWidth/Height vs box), `clipped-text` (text rendered outside an overflow hidden/auto ancestor, or ellipsised, unless the object is `offscreenOk`), `empty-space` on the finished frame, where the finished frame is `max(spec duration, player duration)` so step-less scenes with an engine intro are judged at the end (2D: the drawn pixels, ignoring small clusters such as a title, cover under `MIN_FILL_FRAC` 55% of the stage, and the same test on reported boxes; 3D: the union of the reported boxes, axes and ticks included, must span at least `FILL_3D_SPAN_FRAC` 85% of the stage width or height, or cover 55% by area; the ink check is skipped for 3D), tick/axis labels in 3D are text-like so overlapping tick labels fail `overlap`, `frustum-cut` (3D only: a projected mesh/surface box within `FRUSTUM_EDGE_PX` of a stage edge) |
| timeline | `TIMELINE_SAMPLES` seeks incl. rest frames; no-op step, flicker (> 3 toggles in 0.5 s), determinism (same t, same frame, see Frame comparison), step shorter than `MIN_STEP_S`, static timeline, in-between collisions (fail only if > 25% of interpolated frames collide; resting frames hard-fail) |
| fuzz | slider causality (changing a param changes the frame) and reversibility (back to default restores the frame), on-screen sliders drive the scene, steps forward/back, 3D orbit, seeded random walk (`FUZZ_ACTIONS`, `FUZZ_SEED`) with invariants re-checked after each action |
| a11y | scene name, live region for steps, control names, Tab reachability and focus ring, target size (`TARGET_MIN_PX` 24, 44 recommended on phones), reflow at 320 px without horizontal scroll |
| perf | seek p95 <= `SEEK_P95_MS`, max <= `SEEK_MAX_MS`, long tasks |

## Semantic rules (pluggable)

A rule is `spec -> [Finding]`; append it to `RULES` in `scene_verify_semantic.py` and the `semantic` stage runs it (a crashing rule fails the stage). Rule ids follow `docs/research/AGENT_VIZ_FAILURE_MODES.md`. Implemented: D1 `bar-sort` (nominal bars largest first, "Other" last; exempt when `axis_kind` is temporal/ordinal/positional or the bars are animated frames; `sort:"as_given"` on nominal bars is a warning), D2 `temporal-order` (month/weekday labels out of calendar order), D19 `bar-labels-count`, `bar-bad-value`, `bar-duplicate-label` (and a warning past 12 bars), D15 missing `ylabel`/`unit` and placeholder `x`/`y`/`z` axis labels (warnings), and `inferred-slider` (a 2+ letter name that the normaliser turned into a default 0..3 slider is a fail, a 1-letter one a warning). The normaliser drops its `auto` marker, so undeclared sliders are recognised by their exact default range and `label == name`. Also: D18 `claim-vs-data` (a caption calling a named bar highest/lowest must match the data), D17 `unsourced-number` (warning: a caption number that is no bar value, total or share), D3/D22 `bar-negative` and `bar-dynamic-range` (warnings; the engine always starts bars at zero), D14 `series-unlabelled` (plots only) and `series-duplicate-label`, D9 `too-many-colours`, D12 `cvd-unsafe`, D20 `plot-bad-domain` and `plot-domain-short`, table integrity (`table-ragged`, `table-header-count`, `table-rowlabel-count`, `heat-non-numeric`), and banned encodings (`dual-axis`, `bad-colormap`, `3d-decoration`; D5/D11/D24).

`cvd-unsafe` compares only plot/line series with hex colours, skips identical colours and pairs where one series is dashed and the other solid, simulates protan/deutan/tritan with Machado matrices and fails when the Lab distance is under `MIN_CVD_DISTANCE` 25. A pair whose two series are both labelled is only a warning (the labels carry the meaning); otherwise it fails.

Not implemented (need data the engine does not expose, or a model): D4, D6, D7, D8, D10, D21, D23, D25, D26, D27. D13 and D16 are covered by the contrast and overlap checks.

## Frame comparison

Everything that asks "did the picture change" (motion, load first-frame, timeline seek-away-and-back and `noop-step`, fuzz `dead-slider`, `irreversible`, `noop-step`, `step-back-mismatch`, `dead-orbit`) compares `Frame` objects from `Session.hash()`.

- 2D: two frames are equal only if (a) the scene graph signature (ids, visibility, boxes, text) plus the stage's `outerHTML` are exactly equal, and (b) the stage pixels differ by more than `NOISE_CHANNEL_DELTA` (16 of 255) in no more than `NOISE_MAX_PIXELS` (64) pixels. A moved, recoloured or reworded object changes (a), so close pixels never excuse it.
- 3D (a canvas in the scene): the DOM text of the scene graph plus a block-mean hash of the stage (`HASH_BLOCK_PX` 4, quantised to `HASH_LEVEL` 16 levels). The hash waits `HASH_3D_DELAY_MS` and re-shoots until two consecutive frames agree (`HASH_MAX_TRIES` 4).
- The stage is screenshotted on an integer-pixel clip just inside its edge (`full_page=True`), so a fractional stage position on phone layouts cannot pull in a different sliver of a neighbour.

## Loosened rules

Each of these accepts something an earlier version rejected. All were made because the earlier behaviour produced false failures on the real engine; the thresholds themselves (0.55 fill, 4.5 contrast, etc.) were not lowered.

| Rule | Was | Now | Reason and evidence |
|---|---|---|---|
| 2D frame equality | identical pixel hash | DOM exact and at most 64 pixels beyond a 16-level channel delta | Chrome anti-aliasing noise (at most 9 px, about 12 levels, at grid crossings and rounded corners) gave intermittent `nondeterministic-seek`, `step-back-mismatch` and `irreversible` on 02 (4 of 5 runs) and 03 (3 of 5), with byte-equal DOM. Unit tests: a 9 px, 12-level diff with identical DOM is equal; a 3 px move, a recolour and a one-character label change are not |
| 3D frame equality | identical pixel hash | DOM plus 4x4 block means at 16 levels | fresh loads of 12 differed by 3 to 35 pixels of at most 2 to 8 levels. Side effect: a 3D change smaller than about one block-level step can go unnoticed |
| 3D empty-space | 55% of area, plus ink check | 55% of area or 85% span of stage width/height; ink check skipped | a cube-like figure on a wide stage is height-limited and cannot reach 55% by area; ink area is meaningless for wireframes, axes and translucent surfaces. 11 desktop spans 64% x 69%, so a figure of that size is only accepted if the engine enlarges it, and a tiny 3D figure still fails (unit test) |
| empty-space timing | every sampled frame | finished frame only | intros and step reveals are legitimately sparse (10_dot_product at t=0) |
| fuzz `overlap` on `.label` ids | fail | warn | a slider extreme can bring two labels together without being a layout bug |
| `cvd-unsafe` | any two series | plot/line series, different colours, not mixed dashed/solid; warn if both are labelled | false positives on points, vectors and shared colours |
| `series-unlabelled` | any object | plots only | it flagged a reference line in 03 |
| `check_bounds`, `check_alignment` | all kinds | skip curves (`CURVE_KINDS`) and tick/axis labels | curve boxes legitimately extend past the plot; tick labels are not rows |
| 3D `overlap` | all kinds | text/text only | projected AABBs of surfaces and arrows overlap by construction |
| `clipped-text` | any | skipped for `offscreenOk` objects | intentional entrances from off-screen |
| dead-slider test | frame at the slider's own time | finished frame | objects a slider drives may not appear until a later step |
| replay pill | in the frame | hidden by CSS in the host page | it appears after wall-clock time and made frames differ |

Consequence of the DOM-exact rule: a slider that changes only a DOM attribute with no visible effect is no longer reported as dead.

## Self-test results

Against the mock engine (`tests/scene_fixtures/mock_engine.js`, a DOM test double with fault-injection flags):

- Golden specs: 11, all pass (false-reject rate 0/11, 0%).
- Mutations: 38 broken specs (including clipped-text, empty-space, frustum-cut, overlapping tick labels, frozen-scene, no-autoplay), each must be caught by the intended stage and check: 38/38 caught (recall 100%).
- Attribution precision was last measured before the four visual-defect checks (126/165); the rest are real secondary effects of the same break (e.g. moving a box also trips alignment). Not re-measured.
- Frame-comparison unit tests: noise equal, real changes (3 px move, recolour, one-character label) never equal, a tiny 3D figure still fails.
- Suite: `python -m pytest tests/test_scene_verify.py -q`: 90 passed in 259 s on the last run (skips if Chrome is unavailable).

Against the real engine (`data/scene_examples`, 15 specs), run serially with nothing else running: all 15 pass on the last run, and 02, 03 and 05 each passed 5 of 5 repeat runs. That reflects engine fixes made alongside the verifier changes; earlier runs flagged real engine issues (3D label overlap, off-viewport axis, no-op steps). `test_real_engine_flags_a_tiny_figure_in_a_big_stage` keeps `empty-space` honest using a 2x2 table and a one-line code block, with a two-bar chart as the negative. Clipped code, overlapping 3D tick labels and the frustum cut were fixed engine-side before their checks landed, so those are regression-tested on the mock engine only. The six sparse mock goldens were resized to fit their content, because the pixel `empty-space` check rejects a small drawing on a big stage.

## Limitations

- Model stages (outline, VLM, final rubric) are hooks only; nothing calls a model.
- Self-test recall is measured on a mock engine whose faults I injected, so it shows the checks fire, not that they catch what the real engine or an LLM will produce. Real-engine goldens are the next step once its templates are clean.
- Alignment, spacing and symmetry are inferred from box geometry; they can misjudge intentional asymmetric layouts (allowlist via `contains/annotates/labels`).
- Contrast uses the mode background colour and the max-contrast pixel as foreground; gradients or 3D backdrops can read slightly off.
- The pixel tolerances (16 levels, 64 pixels; 4x4 blocks at 16 levels for 3D) were tuned on one machine with software GL; not claimed across GPUs.
- 3D box checks use projected AABBs, so thin or rotated objects give loose boxes.
