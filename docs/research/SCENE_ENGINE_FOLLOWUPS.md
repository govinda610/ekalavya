# Scene engine: prioritised follow-ups

Date: 2026-11-14. Inputs read: `docs/research/AGENT_VIZ_FAILURE_MODES.md`, `docs/SCENE_VERIFY.md`, `docs/SCENE_ENGINE.md`, `docs/SCENE_EXPORT.md`, `docs/SCENE_EVAL_RESULTS.md` (it still says only Kimi was run; it is stale, see below), `scene_spec.py`, `scene_verify_semantic.py`, `scene_eval.py`, `tools.check_scene`, and the six eval files `/tmp/ev_qwen{flash,max}.jsonl` and `/tmp/ev2_{glm,minimax,qwenflash,qwenmax}.jsonl` (read-only).

## 0. What the eval files actually show (read this first)

The jsonl rows hold `first`/`final` (parsed, valid, ok, errors from `check_scene`, errors capped at 6 per row), the specs, and `first_verified`/`final_verified` as **bare booleans**. The verifier's failing check ids and repair hints were not saved. So for any browser-stage failure I can say "failed", not "failed because of X".

| Run (rows) | first-try ok | after-repair ok | no-JSON on first try | first verified | final verified |
|---|---|---|---|---|---|
| ev2_glm (36) | 24 (67%) | 33 (92%) | 10 | 20/33 | 26/33 (79%) |
| ev2_minimax (36) | 22 (61%) | 35 (97%) | 0 | 16/36 | 27/36 (75%) |
| ev_qwenflash (36) | 14 (39%) | 34 (94%) | 22 | 11/34 | 22/34 (65%) |
| ev2_qwenflash (34, incomplete) | 14 (41%) | 27 (79%) | 20 | 11/27 | 20/27 (74%) |
| ev_qwenmax (36) | 15 (42%) | 31 (86%) | 21 | 11/31 | 21/31 (68%) |
| ev2_qwenmax (27, incomplete) | 14 (52%) | 22 (81%) | 13 | 13/22 | 18/22 (82%) |

Verified denominators are rows that ended with a spec, so they flatter the models that returned nothing. Verification ran only `load, motion, geometry`, not timeline, fuzz, a11y or perf. The glm file is `ev2_glm`; there is no `ev_glm`. One sample per prompt per model at temperature > 0, n = 27 to 36: differences of a few prompts are noise.

Findings that change priorities:

1. **84% of first-try failures are not spec errors.** 205 first tries, 102 failed `check_scene`, and 86 of those 102 are `no JSON object found in reply`. Qwen: 13 to 22 of 27 to 36 prompts. GLM 10, MiniMax 0. 22 rows were still unparseable after 3 repair rounds (Qwen 19, GLM 3). The cause is **not recorded** (replies are not stored). My guess, unverified: reasoning-token or max-token exhaustion leaving empty or truncated text, since `extract_json` needs a closing brace. In the repair loop the model is told only "(no JSON)", which is useless feedback. This is an output-plumbing problem, not a verifier problem.
2. **Of the 16 first tries that parsed but failed, 11 are one error class:** a step's `show` names an object id that does not exist (`curve`, `u`, `line`, `layer0`, `array`, `bars1`) while the real template ids are `pdf, m, eq`, `sq, sqT, v, Av, eq`, `f, eq`, `net`, `arr, code`. The model cannot know template-generated ids because the cheatsheet does not list them. Remaining: `step` used as a param name in `set` (1 prompt, 3 strings), 2D objects in a 3D scene (1), non-numeric `xmin` (1), a bar-values expression (1), `cvd-unsafe` (1).
3. **After repair, `check_scene` ok is 79 to 97%, but browser-verified is 65 to 82%.** The repair loop only sees `check_scene`; roughly 15 to 25 points of "ok" specs still fail layout in a browser. The claim "repair lifts every model to 80-100%" holds for `check_scene` ok (except the two incomplete Qwen runs at 79 and 81%), not for verifier pass. Repair quality therefore means two things: getting parseable output at all, and feeding layout feedback back.
4. **Only one semantic-rule failure survived repair:** `sideA`/`sideC` colours under `cvd-unsafe` (protan distance 23 vs 25 needed) on the Pythagorean prompt. First try for that prompt had distance 12 under deutan. A weak model cannot pick a colour pair by Lab distance from a hint; that should be fixed by code (see I2).
5. Zero of 183 final specs contain a question step, 263 of 805 steps (33%) have no `focus`, 10 specs have no steps, and 36 hand-built specs lack `xlabel`. Median caption is 8 words (too-long captions are not a problem here: 2 of 805 exceed 20 words).

## 1. The ten unimplemented catalogue rules

Evidence column: whether any error string in the eval files, or the engine's current vocabulary, shows the rule would have fired. "None" means I found no case; that is evidence of low frequency in this eval only (36 prompts, 6 runs, mostly algorithm/math scenes, almost no business charts).

| Rule | Catches (one line) | Deterministic or model | Effort | Real failure it would have caught |
|---|---|---|---|---|
| D4 line-baseline-note | non-zero y baseline on a line/plot without a visible "axis does not start at 0" note | Deterministic (needs the rendered or computed y-range; engine autoscales) | 0.5 day | None found. Plots autoscale, so every plot with data far from 0 would trigger it; high false-warn risk. Low value for math scenes. |
| D6 chart-type-fit | wrong chart for the data shape (line on nominal x, bars on a continuous numeric x) | Deterministic lookup on declared kinds; intent needs a model | 1 day for the narrow subset | None in eval. The engine has only bars/plot/table/graph, so the model rarely has a wrong type to pick; the closest real case is "mean vs median using bars" (bars correct). Subset worth doing: `plot` with string-labelled `points`, bars with 20+ numeric labels. |
| D7 pie-cardinality | pie with too many slices | Deterministic | n/a | Moot: the engine has no pie or donut type (`3d-decoration` bans them by name). Build only if a pie is ever added. |
| D8 stack-additivity | stacking ratios or averages | Deterministic with a declared `additive` flag | n/a | Moot: no stacked type exists. |
| D10 size-negative | size encoding over negative values | Deterministic | n/a | Moot: `size` is only the text size s/m/l; no data-driven mark size. |
| D21 axis-type | dates or integers on the wrong axis type | Deterministic | 0.5 day | None. No date axis exists; `temporal-order` (D2) plus `_infer_axis_kind` already cover month/weekday/year labels. Low value. |
| D23 consistent-scales | small multiples with different axis domains | Deterministic | n/a | Moot: one stage per scene, no small multiples. A weak variant (two `plot` objects with different `xmin/xmax` in one scene) is possible; "sin and cos together" prompts are the only candidates and I saw no failure. |
| D25 clutter-budget | too many annotations or emphasis colours | Deterministic count (annotations per step, distinct colours) | 0.5 day | Indirectly. The geometry failures the Kimi eval reports on "dense model-authored scenes" (`overlap`, `clipped-text`, `off-viewport`) are density symptoms, and `MAX_VISIBLE_TEXT` plus `too-many-colours` already cover part of it. A per-step "new visible objects" budget is the useful form (see I3). I could not tie a specific jsonl failure to it because the verifier ids were not saved. |
| D26 direct-vs-legend | at most 4 series: label directly | Deterministic | 0.25 day | Mostly subsumed: `series-unlabelled` already fails plots whose series have no label, and the engine places labels directly. Does not address the one real cvd failure. Skip. |
| D27 emphasis | takeaway chart has exactly one highlighted bar matching the title claim | Heuristic string match against bar labels; real intent needs a model | 1 day, weak | None. Of 805 steps, 33% lack `focus`, so a "step 1 has no focus" warning is the cheap proxy (I4). |

Honest summary: of the ten, **seven cannot fire in the current engine or have no eval evidence**, because the engine's vocabulary removed those failure modes by construction (no pie, stack, size, dates, small multiples). The catalogue was written for free-form chart specs; our spec language is narrower. D6 (narrow subset) and D25 (as a per-step budget) are the only two worth building, and neither is urgent.

The two model-based hooks:

| Hook | What it would add | Evidence it is needed | Verdict |
|---|---|---|---|
| Vision judge | "does this frame look right/clear" beyond geometry | The catalogue's own evidence says VLM critics regress layouts and detect subtle violations poorly (F1 under 0.1); deterministic geometry already beats them (SGA). Nothing in our eval needs pixel judgement: every browser failure named in `SCENE_EVAL_RESULTS.md` is geometry or contrast. | Defer. Use only as a final tie-break once deterministic checks pass, and only if a measured gap appears. |
| Model-based outline stage | check the step plan teaches in a sensible order before spending a browser run | T1 (use-before-define), T4 (claim before data) are deterministic given `show`/`caption`; the model part is "is this a good explanation", which has no ground truth here. | Defer; do I4 and I6 (deterministic) first. |

## 2. Additional improvements beyond the catalogue

Cost: S under a day, M 1 to 3 days, L a week or more. Benefit tags: evidence (measured here) or guess.

| # | Improvement | Grounded in | Cost | Benefit |
|---|---|---|---|---|
| I1 | **Fix the no-JSON failure class.** Log raw reply head, length and finish reason in `scene_eval.py`; make `extract_json` tolerate truncated or prose-wrapped replies; on no-JSON give a specific hint ("your reply had no complete JSON object; reply with only the object, no thinking text") instead of "(no JSON)"; check `max_tokens` and reasoning budget for Qwen/GLM in `providers.py`. | 86 of 102 first-try failures; 22 never recovered | S | Evidence: this is the largest single first-try loss and the main unrecovered final failure. The root cause is a guess until replies are logged; the logging itself is the first step. |
| I2 | **Deterministic auto-fix for `cvd-unsafe`.** When two series are too close, the normaliser or `check_scene` swaps the later one to the next colour in the existing colour-blind-safe cycle, and reports it as a warning rather than asking the model. | Final-failed `sideA`/`sideC` (distance 23 vs 25); Kimi run 3 misses were also `cvd-unsafe` | S | Evidence: only unrepaired semantic failure in the eval; repairs here are a weak-model weakness. Also removes a class of hint the model cannot act on. |
| I3 | **List template object ids in the cheatsheet, and drop (with a warning) a step `show` that names a missing id when a template was used.** Same treatment `focus` already gets. Also ignore an undeclared `step` key in `set`. Prompt side: add one minimal valid step list per template and shorten the "reply with ONLY the object" instruction; the cheatsheet is near its 1200-token budget, so trade text for ids (exemplar gain is a guess, untested here). | 11 of 16 parsed first-try failures; `STEP_ALIASES`/`SET_ALIASES` pattern already exists | S | Evidence: removes about two thirds of spec-level first-try failures. Risk: dropping `show` leaves the object always visible, which is a milder failure than a rejected scene; keep the warning so the author learns. |
| I4 | **Pedagogy checks, deterministic and warn-only:** (a) step 1 introduces at most 3 new objects (T2), (b) every step with `show` also has a `focus` or a `set`, (c) a caption must say what changed: when a step changes a param, the caption should name that param or its value, (d) no `show` before an equation's symbols are defined (T1 as a simple name scan). | 33% of steps have no `focus`; captions are short (median 8 words), so (c) matters more than length | M | Guess on learner impact (no learner data; catalogue marks T1 to T10 "unvalidated"). Cheap to add as warnings, and log violations against learner outcomes before making any of them fail. |
| I6 | **Accessibility gaps the verifier does not test.** Add: reduced-motion honoured at render time (`reducedMotion()` exists in `engine.js`; no stage checks that autoplay and the intro actually stop), keyboard operation of every step control and slider (the a11y stage checks Tab reachability and focus ring, not Left/Right/Space), caption `aria-live` content sanity, and a non-colour cue check for graph nodes/series beyond `cvd-unsafe`. | `SCENE_VERIFY.md` a11y row; `engine.js` already has the hooks and the verifier already runs a Playwright session | M | Evidence of coverage gap only; no failure measured. Contrast and target size are already covered. Worth doing before shipping to learners. |
| I7 | **Export fidelity: narration audio and slider values.** Export has no audio, and sliders export at defaults. Add TTS (captions are already per-step DOM text, so audio is `duration = max(step dur, speech length)`) and a `params` override on the export API/CLI. Also make the exporter reuse `scene_verify` geometry on the exported size (960x540 CSS) since export narrows the card and could clip captions at 16:9 even when the 4-viewport verifier passed. | `SCENE_EXPORT.md` "Not done" and layout step 3 (card narrowed in 60 px steps) | M to L | Narration is a product decision, not a defect. A sanity check that "caption fits at export size" is S and evidence-driven by the design (the exporter measured 13 sampled times, not every step). |
| I8 | **Template coverage by subject, and algorithm trace checks.** (Hand-built algorithm scenes, such as binary search, FSM and for-loop prompts, can show a wrong trace silently; ALGOGEN reports 99.8% vs 82.5% success when a real run supplies the trace. No wrong trace was observed in our files because nobody audited content, so frequency is a guess; templates that run the algorithm, like `_t_array_algorithm` already does, avoid the problem.) Eight templates cover functions, linear algebra, one distribution, neural nets, attention, graph search, array sorting, 3D descent. Eval prompts that ended with no spec after three rounds were in subject areas with no template: Pythagorean proof, eigenvectors, CLT, precision/recall, mean vs median, dot product, Bayes, stack/heap, insertion sort, gradient-descent overshoot. Add templates with fixed ids in this order: classifier threshold (precision/recall), sampling distribution/CLT, dot product/eigenvector (extend `vector_transform`), binary search. | Table in section 0 and the "no JSON" rows listed by prompt | M each | Evidence for where weak models fail to produce anything; guess that a template would fix them (the template tier first-try pass is 52 to 66%, not much better than custom, mostly because of no-JSON and the show-id error; so I1/I3 come first). |
| I10 | **Save verifier results in the eval jsonl and add the missing stages to the eval verify run.** Store `failed_stages`, check ids, and `repair_hints`; add `timeline,fuzz,a11y` on a sample; feed `repair_hints` from the browser verifier into the repair loop for a measured subset. | Section 0 finding 3; `verified()` returns only a bool | S for logging, M for the loop (1 to 6 minutes per spec) | Evidence: without it, the 15 to 25 point ok-vs-verified gap cannot be attributed to a cause. This is the prerequisite for choosing among everything else. |

Eight items (I1 to I4, I6 to I8, I10; numbering has gaps because I5 and I9 were merged into I8 and I3).

## 3. Recommended order (top 5)

| Rank | Item | Why now | Evidence quality |
|---|---|---|---|
| 1 | I10: save verifier ids and hints in the eval; re-run one model | Cheapest step that turns the 15 to 25 point verified gap into named causes; decides whether to fund layout work or content checks | Strong (gap measured) |
| 2 | I1: diagnose and fix no-JSON replies | 84% of first-try failures and all unrecovered finals; probably a token/format setting, not a spec problem | Strong on size, guess on cause |
| 3 | I3: ids in the cheatsheet; drop bad template `show` with a warning | Removes about two thirds of spec-level first-try errors at a few lines of code, same pattern as the existing `focus` fix | Strong |
| 4 | I2: auto-fix `cvd-unsafe` | Only semantic-rule failure that survived repair; deterministic and tiny | Moderate (one case) |
| 5 | I6 (reduced motion, keyboard) plus I4(b,c) as warn-only | Closes real a11y coverage gaps before learner exposure; the pedagogy warnings start collecting data, since the catalogue has no learner-outcome evidence | Weak (coverage and conjecture) |

## 4. Defer

- D7, D8, D10, D21, D23, D26: moot or subsumed in the current vocabulary. Revisit if pies, stacking, sizing, dates or small multiples are added.
- D4, D27: high false-warn rate or heuristic; no evidence.
- D6: do only the narrow subset, after the top 5.
- Vision judge and model-based outline: wait until deterministic gaps are exhausted; the literature says a VLM critic regresses layout and cannot see subtle violations.
- Narration audio, slider overrides on export, WebM button: product choices with no bug behind them; schedule with the learner roadmap.
- New templates (I8): after I1 and I3, because most template-tier failures are format and id problems, not missing templates.

## 5. Caveats

- All numbers come from one sample per prompt at temperature above zero, for 4 to 5 models, with n = 27 to 36 and two incomplete Qwen files. Differences of a few prompts are noise.
- `SCENE_EVAL_RESULTS.md` still states that GLM, MiniMax and Qwen were not run; the jsonl files show they were. That doc needs a rewrite; I did not touch it.
- I did not rerun anything, and I did not read the engine JS beyond a few greps.
- The effort figures are my estimates, not measurements.
