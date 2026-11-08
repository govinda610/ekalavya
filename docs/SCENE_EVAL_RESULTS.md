# Scene authoring eval (weak-model results)

Harness: `scripts/scene_eval.py` (34 -> 36 prompts: 16 template-shaped, 12 custom-object, 8 long-tail; tiers follow
`docs/research/VISUAL_EXPLANATION_COVERAGE.md`). One conversation per prompt. The system prompt is the scene cheatsheet only,
"reply with ONLY one JSON spec". The first reply is scored as **first try**. If it is not ok, the `check_scene` result
is fed back and the model repairs, at most 3 rounds; that is **after repair**. Scores: parsed (JSON found), valid (normaliser accepts),
ok (`check_scene`: normaliser plus semantic rules), verified (`scene_verify` load+motion+geometry in a browser).

## Models

| Model | Status |
|---|---|
| Claude Haiku-class | **Not run.** Eklavya has no Anthropic provider in `providers.py` and no `ANTHROPIC_API_KEY` is set here. Add the key (or a provider entry) and run `--provider ... --model <haiku>`. |
| MiniMax, GLM, Qwen | **Not run**, no API key configured. |
| Kimi k3 (`kimi`, the only configured provider) | Run, below. |

## Kimi k3, n = 36

| | parsed | valid | ok | repairs used |
|---|---|---|---|---|
| Run 1, before the fixes below: first try | 36/36 | 27/36 | 27/36 | |
| Run 1: after repair (check_scene loop) | 36/36 | 36/36 | 36/36 | 10 round trips (8 prompts needed 1, 1 needed 2) |
| Run 2, after the fixes: first try | 36/36 | 35/36 | 35/36 | |
| Run 2: after repair | 36/36 | 36/36 | 36/36 | 1 round trip |

By tier, run 1 first try ok: template 12/16, custom 9/12, long-tail 6/8. Every failure was repaired within 2 rounds.
Run 1 to run 2 is one sample each from a temperature>0 model, so treat the jump (75% to 97%) as "fixes helped and noise is a few
prompts", not as a precise gain.

**Verified (browser), run 2, every third prompt, n = 12:** pass 4/12 after repair. Of the 8 fails:
- 3 are `nondeterministic-first-frame` (also seen once as a flake on a spec that then passed). Root cause is not the spec: the replay hint pill
  (`.ek-hint`, bobbing animation) appears after `duration + 300 ms` of wall time, so a long-lived verifier session hashes the stage with the pill and a
  fresh one without. Verifier-side fix: mount with autoplay off, or hide `.ek-hint` before hashing.
- 3 are geometry on dense model-authored scenes: `overlap` (a point label sits on another point or label), `off-viewport`, `clipped-text`.
- 1 `contrast`, 1 `empty-space` (an attention heatmap that leaves most of the stage empty).
First-try verified rates were not collected (an in-loop run costs about 1 to 6 minutes per spec).

## Five most common first-try failure types (run 1, count of prompts)

1. Coordinate/expression uses a name that is not a param, e.g. `x` inside a point's `at` (4)
2. `steps[].set` names a param that was not declared, e.g. `mean`/`std` for the distribution template's `mu`/`sigma` (3)
3. A slider named `t` (reserved), which also cascades into many "unknown name 't'" errors (3)
4. `steps[].focus` names an object id that does not exist (2)
5. A 2D object (`point`) inside a 3D scene (1)

## What changed because of this

- `t` is now a legal param name (it was reserved for nothing).
- `steps[].set` accepts `mean`/`std`/`sd`/`stdev` as aliases for `mu`/`sigma`.
- A `focus` that names a missing object is dropped with a warning instead of failing the scene (it is only a highlight).
- Cheatsheet: coordinates take only numbers and param names, `set`/`focus` must use declared names and ids, 3D scenes take 3D objects only.
- Run 2 after these: the only first-try failure left was one `bars/points needs at least 2 points`, repaired in one round.

Still open: coordinate expressions that use `x` (category 1) are not auto-fixed, only repaired by the loop; the geometry failures
above are engine-side layout for dense custom scenes (labels do not avoid point marks).


## Dense-scene geometry fixes (round 2)

Browser verify (load + motion + geometry + semantic), pass rate of final (after-repair) specs:

| set | before | after |
|---|---|---|
| Run 2, every 3rd prompt (n = 12, 8 failed) | 4/12 | 9/12 pass; 2 are now rejected by `check_scene` before they render (bars with expression values), 1 passes after the label-baseline fix |
| NEW stratified 12 from a fresh run 3 (rows 1,4,...,28 plus 2 re-asked tail prompts) | 5/10 on the first verify of the original ten (the other five: contrast+overlap, empty-space, clipped-text+contrast, a verifier crash, clipped-text+nondeterministic+off-viewport) | 12/12 |

Caveats: the new 12 were diagnosed and fixed in the same session, so 12/12 is "the failures I could reproduce are fixed", not a blind
holdout. Run 3 itself (cvd rule on, fresh sample) reached ok 20/30 first try and 28/30 after repair on the 30 prompts Kimi answered
(6 hit a 429); the repair misses were the verifier's `cvd-unsafe` rule on scenes with many labelled points/vectors.

Causes fixed (engine, not thresholds):
- Labels are placed after drawing, by measuring: first spot that avoids other labels, point/curve marks and straddling another object's edge
  (given spot, +-17 px, flipped side, then rings out to 120 px); near-equal baselines (<= 6 px) are snapped together when nothing is in the way.
  Labels over 28 chars are cut with an ellipsis and keep the full text in a `<title>` tooltip. Label colour is lightened until it reaches 4.5:1 on
  the stage (colour-blind-safe blues like #0072B2 were 3.7:1).
- Plot y-range no longer clips a narrow peak (percentile clip now only drops asymptote-sized outliers), and point-series plots set their own range.
- Stacked main-region panels (a figure plus bars/graph) kept `flex: 1 1 0`, which collapsed the figure to zero height on a phone; they keep their height now.
- Display equations shrink to fit their panel (and refit once KaTeX fonts load) instead of clipping.
- Graphs: nodes whose label is wider than the circle become pills (labels were cut), the circle layout is an ellipse that fills a wide stage,
  overlapping pills are pushed apart, long node labels are cut with a tooltip. Heat-map tables fill a wide stage (cells no longer forced square).
- Side/top/bottom table headers wrap instead of widening the table past its panel. Bars are drawn at 0.7 opacity (0.55 measured under the contrast check on teal).
- `.ek-hint` sits beside the title, outside the stage (it no longer changes hashed frames), has no bobbing animation, is hidden under 520 px, and the title
  leaves room for it.
- Normaliser: bars values must be plain numbers (an expression silently became 0 and drew empty bars: now an error the tutor can repair);
  dark hex colours (black, navy) are lightened to 3:1 on the dark stage; the default colour cycle starts with four colour-blind-safe colours
  (teal, vermilion, violet, yellow); cheatsheet says to leave colour off when unsure.

## Other models and the vision-judge trial: NOT RUN

The GLM, MiniMax and Qwen evals and the vision-judge trial have **not been run**, because no API keys are configured in this environment (no `.env` in the
worktree; `glm`, `minimax` and `qwen` report "not configured"). Kimi k3 is the only model evaluated, so every number above is Kimi only. There are no results
for any other model and none should be inferred.

Requested models, with the ids in `providers.py`: GLM `glm-5.3-flash`, MiniMax `MiniMax-M3` (there is no "3.1 flash"; M3 and M2.7 are listed), Qwen
`qwen3.8-flash` and `qwen3.8-max-preview`. Key env vars (any one per provider):
- GLM: `EKLAVYA_GLM_API_KEY`, `GLM_API_KEY`, `Z_AI_API_KEY`
- MiniMax: `EKLAVYA_MINIMAX_API_KEY`, `MINIMAX_API_KEY`
- Qwen: `EKLAVYA_QWEN_API_KEY`, `QWEN_API_KEY`, `DASHSCOPE_API_KEY`

Command, once the keys are exported (the harness is sequential per model, so run the models as separate parallel processes):

    python scripts/scene_eval.py --provider <glm|minimax|qwen> --model <id> --verify --out /tmp/ev_<name>.jsonl

The vision-judge trial has no script yet; it needs a vision-capable model key as well.

## Final state of the engine as evaluated

The Kimi numbers above predate the last engine changes (pan disabled and label re-projection, flat background, whole-pixel 3D labels, `seek()` clearing
overrides, axis autoscale for arrows-only 3D, `cvd-unsafe`). The lead's clean verifier run after those changes passes all 15 shipped examples and the test
suite passes; the Kimi eval was not re-run afterwards. `check_scene` rules, including `cvd-unsafe`, are listed in `docs/SCENE_ENGINE.md`. The 2D
exact-hash flakiness on examples 02/03/05 under load is documented there as a verifier-side issue.
