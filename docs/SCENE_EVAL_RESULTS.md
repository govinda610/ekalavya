# Scene authoring eval (weak-model results)

Harness: `scripts/scene_eval.py` (34 -> 36 prompts: 16 template-shaped, 12 custom-object, 8 long-tail; tiers follow
`docs/research/VISUAL_EXPLANATION_COVERAGE.md`). One conversation per prompt. The system prompt is the scene cheatsheet only,
"reply with ONLY one JSON spec". The first reply is scored as **first try**. If it is not ok, the `check_scene` result
is fed back and the model repairs, at most 3 rounds; that is **after repair**. Scores: parsed (JSON found), valid (normaliser accepts),
ok (`check_scene`: normaliser plus semantic rules), verified (`scene_verify` load+motion+geometry in a browser).

## Models

| Model | Status |
|---|---|
| Kimi k3 | Run earlier (three runs, sections below). Not re-run in the 2026-11 round. |
| GLM `glm-5.3-flash`, MiniMax `MiniMax-M3`, Qwen `qwen3.8-flash`, Qwen `qwen3.8-max-preview` | Run in the 2026-11 round, section "Four-model round" below. |
| Claude Haiku-class | Not run. Eklavya has no Anthropic provider in `providers.py`. |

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

## Four-model round (2026-11): GLM, MiniMax, Qwen flash, Qwen max

Same harness (`scripts/scene_eval.py --verify --n 36`), same 36 prompts, one sample per prompt, one run per model, `max_tokens = 4000`
for every call. Raw rows: `/tmp/ev2_{glm,minimax,qwenflash,qwenmax}.jsonl` (not in the repo). "Answered" means the harness got far enough to
score a first reply. Rows that did not (an exception in the loop) are excluded from the "of answered" columns, so the share of all 36 is given too.

| Model | Answered | First-try ok | After-repair ok | Verified, first try | Verified, after repair |
|---|---|---|---|---|---|
| GLM 5.3 flash | 36/36 | 24/36 | 33/36 | 20/36 | 26/36 |
| MiniMax M3 | 36/36 | 22/36 | 35/36 | 16/36 | 27/36 |
| Qwen 3.8 flash | 35/36 | 14/35 | 27/35 | 11/35 | 20/35 |
| Qwen 3.8 max preview | 34/36 | 15/34 | 23/34 | 14/34 | 19/34 |

Verified as a share of all 36 prompts (unanswered or spec-less rows count as not verified):

| Model | First try | After repair |
|---|---|---|
| GLM | 20/36 (56%) | 26/36 (72%) |
| MiniMax | 16/36 (44%) | 27/36 (75%) |
| Qwen flash | 11/36 (31%) | 20/36 (56%) |
| Qwen max | 14/36 (39%) | 19/36 (53%) |

Notes on reading the tables:
- Verified is the browser pipeline (load + motion + geometry) on the spec. A row with no spec cannot be verified, and the harness leaves it out of the
  verified denominator in the per-run summary, which flatters the models that fail to produce JSON. The all-36 table avoids that.
- Verified can be lower than ok: a spec can pass `check_scene` and still fail the browser stages. After repair, 7 (GLM), 8 (MiniMax), 7 (Qwen flash) and 4 (Qwen max)
  specs that were ok did not verify. Those were not categorised here.
- By tier, first-try ok / after-repair ok: GLM template 14/16 to 16/16, custom 7/12 to 11/12, long-tail 3/8 to 6/8. MiniMax template 10/16 to 16/16, custom 6/12 to 12/12,
  long-tail 6/8 to 7/8. (Qwen tiers are over 35 and 34 answered rows and are not listed.)

### The repair loop helps every model

Up to three check_scene feedback rounds raised ok for all four: GLM 24 to 33, MiniMax 22 to 35, Qwen flash 14 to 27, Qwen max 15 to 23 (counts of ok rows), and
verified rose for all four as well. Repairs used (rounds, summed over answered prompts): GLM 23, MiniMax 20, Qwen flash 48, Qwen max 45. The loop did the most for the
models whose first reply failed on semantic errors (MiniMax, 13 of its 14 first-try failures repaired); it did the least for the models whose first reply was empty
(see the token-cap section), because a repair round that hits the same cap returns the same empty reply.

The only semantic failure left after repair, across all four models, was one `cvd-unsafe` colour pair (MiniMax: `sideA` and `sideC` too close under protanopia).
Every other unrepaired row (GLM 3, Qwen flash 8, Qwen max 11) ended on "no JSON object found in reply".

### Why most first-try failures are not format failures (max_tokens)

All four runs used `max_tokens = 4000`. A separate diagnostic found that most first-try "no JSON object found in reply" failures are not the model ignoring the format.
The model's extended-thinking tokens count against `max_tokens`, so the reply is either empty (a thinking block only, `stop_reason = max_tokens`) or cut off mid-JSON.
In a 10-prompt Qwen flash sample, 4 replies were empty with thinking, 1 was truncated and 5 parsed; for GLM, 1 of 6 sampled was empty. That sample is small.
The product's tutor cap was 4096 and has since been raised to 16000, and `scripts/scene_eval.py` now takes `--max-tokens` (default still 4000). So the numbers here
describe the old 4000 cap. The first-try columns, and the after-repair columns for the models with many empty replies, understate what these models can do with the
current cap. They are numbers about a token budget at least as much as about scene authoring. GLM and Qwen are the most affected (GLM first-try parse failures 10/36,
Qwen flash 21/35, Qwen max 19/34); MiniMax had none (36/36 parsed first try), so its failures are semantic.

### GLM unanswered prompts

In this round GLM answered 36/36 with no exception rows, so there is nothing to diagnose in the new data. The earlier run (27/36 answered) is where the nine
missing prompts occurred; its log and jsonl were deleted before this analysis, so the cause of those nine is **not known**. Because the same model and key answered every prompt
this time, a transient provider-side problem (rate limit, timeout or provider error) is the most likely explanation, but that is an inference, not something read
from a log. The harness records the exception type and the first 120 characters of the message in the row's `error` field, so a future run will show it directly.

Qwen had exception rows in the rerun: 1 for flash (central limit theorem) and 2 for max (client/gateway/database sequence; cross-entropy), all
`SceneSpecError: spec must be a JSON object like {"title":..., "objects":[...]}`. These count as unanswered in the tables above. I did not trace where in the harness this is
raised, so I have not established whether it is a model reply problem or a harness path.

### Traversal and sorting: rerun against the stable templates

The first (overlapping) runs happened while the traversal/array templates in `scene_spec.py` were being edited, so some failures there may have been artefacts. The full
four-model rerun was made against the working tree after the edits. The subset is the five prompts BFS, DFS, bubble sort, insertion sort, binary search. There is no merge sort prompt in
the harness. Only Qwen has an original run to compare with (the original GLM and MiniMax outputs were lost). Entries are first try ok / after repair ok / after repair verified.

| Prompt | Qwen flash original | Qwen flash rerun | Qwen max original | Qwen max rerun | GLM rerun | MiniMax rerun |
|---|---|---|---|---|---|---|
| BFS | ok / ok / yes | ok / ok / yes | ok / ok / yes | ok / ok / yes | ok / ok / yes | ok / ok / yes |
| DFS | ok / ok / yes | ok / ok / yes | ok / ok / yes | ok / ok / yes | ok / ok / yes | ok / ok / yes |
| Bubble sort | fail / ok / yes | ok / ok / yes | ok / ok / yes | ok / ok / yes | ok / ok / yes | fail / ok / yes |
| Insertion sort | fail / ok / yes | ok / ok / yes | fail / ok / yes | fail / fail / no | fail / ok / yes | ok / ok / yes |
| Binary search | fail / ok / yes | fail / ok / yes | fail / ok / yes | ok / ok / yes | ok / ok / yes | ok / ok / yes |

All 5 verified after repair in every column except Qwen max rerun insertion sort, which ended on "no JSON object found" (the token-cap pattern above, not a template failure). The
traversal/sorting prompts did not show template-specific failures in any run, in the original or the rerun. First-try differences between original and rerun for Qwen are the
same size as run-to-run noise elsewhere in the table, so the rerun does not show that the template edits changed anything for these prompts. It only shows they are not
failing now.

### Original run vs rerun, same Qwen models, all 36 prompts

| | Original first / after repair (of 36) | Rerun first / after repair (of answered) |
|---|---|---|
| Qwen flash | 14 / 34 | 14/35 / 27/35 |
| Qwen max | 15 / 31 | 15/34 / 23/34 |

Qwen after-repair ok was lower in the rerun for both models (34 to 27, 31 to 23) while first try was unchanged. Why was not investigated; the rerun was interrupted
and resumed (see below), more repair rounds ended in empty replies, and a single sample per prompt from a temperature>0 model moves a few prompts. Do not read this as a regression
or an improvement.

### Run history for the Qwen files

The two Qwen reruns hung for about four hours on a single call, were killed, and were finished with `--resume` using the updated `scripts/scene_eval.py`. Some Qwen rows
were therefore produced by the updated harness. In `ev2_qwenmax.jsonl` those rows carry extra fields (`first_verify_failures` / `final_verify_failures`); the earlier rows do not.
Scoring logic is the same in both. The 4000 cap applied throughout.

### Limitations and what the numbers do not show

- 36 prompts, one sample each, one run per model. A model at 24/36 vs 22/36 is not a ranking; a few prompts flip between runs for the same model (Kimi run 1 to run 2, Qwen original to rerun).
- Judge is the verifier (`check_scene` plus the browser stages `load`, `motion`, `geometry`), not a human. A spec can pass and still teach the wrong thing or look poor; a spec can fail on a verifier quirk.
- Verified numbers use only the three browser stages in `VERIFY_STAGES`, not the full pipeline, and the 2D exact-hash flakiness noted below can mark a good spec as failed.
- All numbers are for the 4000-token cap. They say nothing about each model's best-case scene quality, and they mix scene-authoring ability with how much of the budget the model's thinking uses.
- Tiers: the prompts are mine and lean toward template-shaped requests (16 of 36). The numbers do not predict performance on a learner's own wording.
- The runs measure authoring one scene from a one-line request with only the cheatsheet. They do not measure the tutor in a real conversation (tools, context, follow-ups).
- The vision-judge trial has not been run and there is no script for it.
- GLM's earlier 27/36 and the original GLM and MiniMax outputs are lost, so nothing is compared for those two beyond this round.

### What to rerun

1. All four models once at `--max-tokens 16000` (`python scripts/scene_eval.py --provider <p> --model <id> --verify --max-tokens 16000 --out ...`), to measure scene authoring rather than the token cap.
2. Record the exception type for any unanswered row (the harness already writes `error`), in particular the Qwen `SceneSpecError` rows.
3. Categorise the "ok but not verified" rows (7, 8, 7, 4) by verifier failure.
4. Repeat each model two or three times, or run a second prompt set, if differences of a few prompts matter for a decision.
5. Kimi k3 on the same stable working tree for a like-for-like row.

## Final state of the engine as evaluated

The Kimi numbers above predate the last engine changes (pan disabled and label re-projection, flat background, whole-pixel 3D labels, `seek()` clearing
overrides, axis autoscale for arrows-only 3D, `cvd-unsafe`). The lead's clean verifier run after those changes passes all 15 shipped examples and the test
suite passes; the Kimi eval was not re-run afterwards. `check_scene` rules, including `cvd-unsafe`, are listed in `docs/SCENE_ENGINE.md`. The 2D
exact-hash flakiness on examples 02/03/05 under load is documented there as a verifier-side issue.
