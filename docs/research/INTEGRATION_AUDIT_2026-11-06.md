# Integration audit, 2026-11-06

Read-only audit of `eklavya-campaign-wt` (HEAD 86f70ed). Evidence is from code, not docs. Effort: S under 0.5 day, M 1-2 days, L 3+ days.

## Checklist A: learning-harness ideas

| # | Idea | Status | Evidence | Gap / effort |
|---|---|---|---|---|
| A1a | Confidence per answer | DONE | `db/schema.sql:98` (`attempts.confidence` 1-3); `tools.py:565-650` `record_attempt`; `scoring.py:20` (`CONFIDENCE_P`); `progress.py:140` `calibration()` (Brier, bias, confidently_wrong) | None |
| A1b | Free-text reasoning captured per answer | MISSING | `attempts.detail` is just the concept name (`tools.py:647` writes `concept`). No reasoning column. Rubric judge sees the answer, but only the score is stored (`tools.py:775-860`). | Add `attempts.reasoning` and pass it through the grade tools: S-M |
| A1c | Short predict, teach, verify steps | PARTIAL | Prompt-only: "predict this plot" (`prompts.py:93`), code_reading compares to the learner's prediction (`prompts.py:172`). No step structure and nothing stored. | Add a `lesson_steps` table plus a prompt protocol: M |
| A2a | Knowledge graph with prerequisites | DONE | `schema.sql:220` `curriculum(concept, prereqs, pillar)`; `pillars.prereq_pillars` (`tools.py:59-89`); topological sort in `report.py:207`; seed 137 concepts / 6 pillars (`data/seed_curriculum.json`) | None |
| A2b | Per-node mastery AND due date | PARTIAL | Node "done" is binary (any correct attempt, `report.py:296`). FSRS `cards.ref` is keyed by concept slug with a `due` column (`schema.sql:63-72`, `scheduling.py:31-45`). Mastery and due are never joined into one node view. | Join `cards` to curriculum nodes and expose them in `forest_map`: S-M |
| A2c | Problem tagged with the nodes it tests | PARTIAL | `items` has `pillar_id`/`axis`/`item_key` but no concept column (`schema.sql:81`). `tutor_turns.concept` exists and `attempts.detail` holds the concept, so it is only implicit. Benchmark items have `pillar` only. | Add `items.concepts` (multi-tag) and fill it in `_get_or_create_item`: M |
| A3 | FSRS per-card stability, difficulty, due, lapses | DONE | `scheduling.py:15-45` (py-fsrs `Scheduler`, confidence mapped to Rating); `schema.sql:63-72`; `suggest_focus` pulls `due_now()` (`tools.py:372-412`); `schedule_review` (`tools.py:1126`) | Minor: lapses are incremented in SQL, not read from the card |
| A4a | Bayesian knowledge tracing per concept | MISSING | grep for bkt/bayes finds nothing in `src`. Only an Elo-style `update_elo` on pillar/axis cells (`scoring.py:24`) and Rasch θ at sittings (`benchmark.py`). | Add a `concept_mastery(p_known, ...)` table with a BKT update in `record_attempt`: M |
| A4b | Per-concept error-pattern tracking | PARTIAL | `misconceptions(concept, wrong_model, identified, resolved)` (`schema.sql:153`), written by `schedule_review` (`tools.py:1141`). `suggest_focus` surfaces concepts with n>=2 unresolved (`tools.py:386-399`). No automatic write on failed graded attempts and no error-type taxonomy. | Auto-log on `correct=0` with an error label from the grader: S-M |
| A5a | Golden learner-state cases | MISSING | No eval/golden dirs. Tests are unit tests. `tests/test_benchmark.py` covers the θ ruler, not tutor behavior. | Build `evals/` with 6 golden learner states: M |
| A5b | LLM judges for tutor behavior | PARTIAL | `verify.rubric_judge` (`tools.py:809`) is a different-model judge for grading LEARNER answers; `assist.py` judges the candidate's AI usage. Nothing judges the TUTOR's pedagogy (gap-to-pedagogy, modality fit). | M |
| A5c | Baseline | MISSING | No baseline-prompt runner. `experiments.py` is single-case intervention starts and pre-registrations (outcome measurement, not prompt evals). | Part of A5a: M |
| A6a | Difficulty = #ideas x cue familiarity | MISSING | Item difficulty is a hand-authored 1-5 integer (`schema.sql:85`, `benchmark_items.difficulty`). No cue/idea-count model. | L (needs the item tagging from A2c) |
| A6b | Minimal hints | PARTIAL | Prompt ladder "decompose, pseudocode, doc, minimal hint" (`prompts.py:279, 431`); `attempts.hints_used` column exists (`schema.sql:102`) but `record_attempt` never sets it (`tools.py:644-648`). | Wire `hints_used` and count tutor hint turns: S |
| A6c | Prerequisite-gated teaching | PARTIAL | The map locks nodes whose prereqs are not mastered (`report.py:293-297`). It is display only: the tutor prompt and tools do not refuse or backfill an unmastered prereq (`prompts.py:191` only describes pillar ordering). | Have `suggest_focus` or a new check return the blocking prereqs: S-M |
| A6d | Interleaved practice | PARTIAL | Prompt-instructed (`prompts.py:39-41, 161, 270, 349`), and `suggest_focus` mixes weak cells with due cards. No code-enforced scheduler and no `interleave_with` edge. | S-M |
| A7a | Modality adaptation after repeated failures | MISSING | `learning_prefs` is a free key/value store (`tools.py:131-175`) with no failure-triggered switch. `tutor_turns.turn_kind` and `led_to_correct` are logged (`schema.sql:123`, `tools.py:650-660`), so the data exists to pick the best move, but nothing reads it. | M |
| A7b | Cost meter | MISSING | Token usage is read only in `session_extract.py:235`. No per-session cost accounting. | S |
| A7c | Prompt caching | PARTIAL | Sticky provider order to keep the provider-side cache warm (`config.py:64`, `fallback.py:60`). No explicit `cache_control` markers. | S |

## Checklist B: borrowed learning-site patterns (forest and UI)

| Pattern | Status | Evidence | Gap / effort |
|---|---|---|---|
| 5-level mastery fill (Attempted, Familiar, Proficient, Mastered) | MISSING | Concept status is 3-state done/avail/lock (`report.py:294-297`). Grove status is 4-state blossoming/active/unlocked/locked (`report.py:251-258`). The skill grid has `level_of(rating)` (`report.py:43`) but it is not on map nodes. | Compute a level per concept from attempts, accuracy, and FSRS stability, then add a glyph fill in forest2d: M |
| Review-due decay chip | PARTIAL | `due_count()` (`report.py:102`) and `ov['due']` feed the overview page text "N review(s) due" (`overview_view.py:210`) and the agent greeting (`report.py:656`). No chip in the forest or resume strip, and no mastery decay. | S-M |
| Single "up next" node | DONE | `recommendNext(groves)` (`forest2d.js:2924`), used at `forest2d.js:3147` and `3226` | Verify it is the only primary CTA: S |
| Label fade by proximity | MISSING | No hits in forest2d/forest3d. `forest_road.js:665` fades trees by depth only. | S-M |
| Dim-by-default trail (lit earned path) | PARTIAL | `forest3d.js:433-460` has a cool, dim path beyond the active grove; `forest2d.js:495-499` dims the sanctum by progress. Not enforced as the 25% dim rule for locked groves in the 2D map. | S |
| Full/Neighbors focus + progress filter | MISSING | No neighbor-focus or filter code. `report.py:389` exposes grove edges, so the data is ready. | M |
| Curriculum codex outline | MISSING | No outline or accordion list for the map. | M |
| Streak | DONE | HUD flame (`webapp.py:3032`), overview chip (`overview_view.py:186`), greeting (`report.py:652`), leaderboard column | None |
| Week dots | MISSING | No 7-day dot UI. Per-day data exists in `progress.py` (daily accuracy, `report.py:160`). | S |
| Check-continue morph + "Why?" pill | MISSING | No match in `webapp.py`. Chat-driven, so no inline check/continue control. | M |
| Step-progress bar per lesson | MISSING | None. The overview has XP ring and mastery bars only. | M |
| Bottom-sheet node detail | PARTIAL | A drill-in grove view exists (`report.py:363`, `forest2d.js:3221`). Bottom-sheet form not confirmed. | S |
| Typed question types | PARTIAL | Grader dispatch supports code, numeric, symbolic, units, choice (`graders.py:253-277`). These are chat-delivered. No dedicated interactive question UI. | M-L |

### Question bank: where it lives

Three separate stores:

1. **Interview questions.** `questions` table (`schema.sql:252`), unique on question text. Seeded from `src/eklavya/data/seed_questions.json` via `seed_questions.ensure_seeded` (`db/store.py:395`). It only loads when the table is empty, and `_insert_items` can top up an existing bank. **540 questions**, topics led by ml 47, llm 40, behavioral 30, rag 29, system-design 25.
   - New questions: `tools.add_question` (`tools.py:941`), the agent via `web_search`, and the `eklavya refresh-questions` CLI (`cli.py:753`, `questions_refresh.py`).
   - A throttled auto-refresh (24h) runs at session start (`questions_refresh.py:36-40`, `webapp.py:469`). It needs a Tavily or Serper key.
   - These are prompts for the tutor to ask. They carry no answer key and no node tags.
2. **Graded benchmark items.** `benchmark_items` (`schema.sql:327`): about 33 frozen items (`benchmark.py` `_STARTER_ITEMS` about 20 coding, `_SUBJECT_STARTER_ITEMS` about 13 maths/stats), seeded by `benchmark.seed_items` (`benchmark.py:173`). Deliberately walled off from teaching.
3. **Per-learner drills.** `items` (`schema.sql:81`) is created on the fly by `_get_or_create_item` (`tools.py:517`) from the tutor's generated drills.

**Fan-out / generation script:** none.
- `scripts/build_seed_questions.py` is a one-off hand-curated generator. Its docstring says it was removed after one run.
- `scripts/seed_ai_curriculum.py` and `scripts/seed_supplement.py` add curriculum concepts (dry-run, then `--apply`).
- Nothing generates items per concept, with answer keys and node tags, at scale.

## Top 5 gaps to close next (ranked by value over effort)

1. **Capture reasoning text and hints per attempt (A1b, A6b).** Add `attempts.reasoning`, set `hints_used`, and log the tutor move. Cheap, and it feeds BKT, error patterns, and the evals. Effort S-M.
2. **Unify per-node mastery and due, and add the 5-level glyph and due chip (A2b, B1, B2).** Join `cards` and `attempts` per concept into a level and a due flag in `forest_map`, then render the fill and chip. This also fixes the binary done/locked limitation. Effort M.
3. **Per-concept BKT and automatic error-pattern logging (A4a, A4b).** New `concept_mastery` table updated in `record_attempt`; log a `misconceptions` row on every failed graded attempt. Effort M.
4. **Eval harness (A5).** `evals/` with about 6 golden learner states, 2-3 tutor-pedagogy judges, and a baseline prompt run. This is the differentiator in the research. Effort M, and it protects every later prompt change.
5. **Enforce the prerequisite gate in the tutor path (A6c, A6d).** Have `suggest_focus` return blocking prereqs and a backfill order, with interleave edges. The data already exists in `curriculum.prereqs`. Effort S-M.

Next tier: concept-tagged items plus a per-concept question fan-out script (A2c, A6a, bank); Full/Neighbors focus and codex outline (B6, B7); week dots and label fade (S each); cost meter and `cache_control` (S).
