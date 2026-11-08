# Agent / LLM Visualization Failure Modes and Automated Checks

Date: 2026-11-07. Scope: what goes wrong when LLMs (including small ones) generate charts, explainer scenes, animations and 3D, and how to catch it automatically on a JSON scene spec, scene graph or screenshot.

## 0. Evidence legend and honesty notes

- **[V]** = I fetched and read the passage in the paper/post (full text or abstract text returned by the fetch tool).
- **[S]** = only seen in a search-result snippet or title; not read.
- **[C]** = visualization-design canon or my own engineering heuristic (Tufte, Cleveland-McGill, Few, Draco rule set, WCAG). Not LLM-specific evidence; thresholds are defaults to tune, not measured optima.
- Not retrieved: HN, Reddit and X threads (the search tool returned only blogs/Substack; social_fetch needs a URL I did not have). Practitioner evidence below is therefore blogs and newsletters only. Plot2Code, nvBench, ChartGPT, Chat2Vis and LIDA papers were found but their error tables were **not** read ([S] for any claim about them).
- Many sources test 2023-2025 models. Frequency numbers are model- and benchmark-specific; do not treat them as rates for current small models. Small-model-specific rates are essentially absent from the literature; we should measure our own (Section 4, item T10).

## 1. Catalogue of documented failure modes

### 1.1 Data-encoding errors

| Failure | Evidence |
|---|---|
| Illegal / wrong sort order (asked-for sort not applied; sort order wrong) | [V] VisEval Fig.1: GPT-3.5 "fails to sort as specified"; VisEval's legality checker has an explicit sorting check vs annotated meta-information (arXiv 2407.00981). [V] Cotgreave (Chart Chat, 2026-05-02): ChatGPT-4 line chart with months sorted alphabetically, x-axis labelled 1-12 which hid the error. This is Govind's "unsorted bars" class: no benchmark found tests "should this bar chart be sorted by value" as a design default; VisEval tests sort only when the query asks. |
| Wrong data mapping (wrong column on y, count vs sum) | [V] VisEval Fig.1: Gemini-Pro mapped "sum of Tonnage" to y instead of "count". VisEval issue class I2 "selecting incorrect data columns". |
| Missing / inaccurate legend or colour-to-category mismatch | [V] VisEval Fig.1 (Gemini: no legend for the "Cargo ship" colour); I2 "plotting inaccurate legends". |
| Hallucinated numbers / derived stats in labels, KPI cards | [V] 33 Sticks (2025-11-25): Claude dashboard mixed correct totals with invented comparisons ("37.6% vs H2 '23" with no such data; "June organic exceeded January's total" false: 58.3K < 60.8K) and garbled x-axis labels. [V] Cotgreave 2026-05-02: Claude Code dashboard hard-coded wrong "peak worker surplus" (said 2008, true peak 2001; surplus 2.4M wrong); error persisted across every iteration and nobody noticed. Stat tiles hard-coded in HTML are the hotspot. |
| Chart type mismatch / wrong chart rendered | [V] Pere-Pau Vazquez "Are LLMs ready for Visualization?" (arXiv 2403.06158): ChatGPT-4 got 19/24 chart types right; failures: bullet chart, graduated-symbol map drawn as choropleth, pictogram. ChatGPT-3 16/24; dot plot became connected scatter, grouped bars dropped elements. [V] ChartMimic (2406.09961) error analysis: confusion between similar chart types and insertion of non-existent text. |
| Wrong axis scale type (continuous vs categorical vs temporal); integer dates plotted as epoch (1970s) | [V] braindetox/Flint post (2026-08-03): axis type errors, integer YYYYMM dates parsed wrong. Note: a vendor blog promoting a spec language, so read the "hard to catch" ratings as opinion. |
| Stacking non-additive values (ratios, averages) | [V] same Flint post ("almost never caught"). Draco has a `stack_discrete`-style rule [V, 2602.20084 principle list]. |
| Truncated / non-zero bar baseline, dual axes, 3D effects, missing titles, inconsistent tick intervals | [V] Lo and Qu, "How Good (Or Bad) Are LLMs at Detecting Misleading Visualizations?" (2407.17291): LLMs can identify 3D effects, dual axes, truncated axes; they over-criticise valid charts; ten most common pitfalls tracked: truncated axis, missing title, dual axis, misrepresentation, missing axis title, missing legend, inconsistent tick intervals, not data, selective data. This is detection, not generation, but it is the best published list of what to check. |
| High-cardinality encodings (shape > 8, categorical colour > 10, ordinal > 30), size encoding with negative values, line/area on discrete x, y without x | [V] Draco-derived principle list in "Do LLMs Understand Data Visualization Principles?" (2602.20084). |
| Subtle perceptual violations go undetected by LLM judges | [V] same paper: best model Gemini-2.5-Flash F1 = 0.678 text-only, 0.716 with image, but F1 < 0.10 on subtler perceptual constraints. Models fix far better than they detect (94.3% enforcement, but only ~28% net violation reduction because fixes add new violations). |
| Edits cause regressions ("make bars blue" reverts width, tick interval, labels overlap) | [V] Flint post (same caveat). Relevant to iterative repair loops: re-run the full check suite after every repair. |
| Misleading colour: rainbow maps, sequential on diverging data, colour-only encoding, colour-blind unsafe | [C] Not found as an LLM-specific measurement. [V] Flint post lists "sequential ramps on diverging fields, rainbows across 20 categories". |
| Unreadable overlapping labels / text beyond canvas | [V] VisEval: "text extending beyond the canvas", GPT-4 "overflow issues that impact readability"; GPT-3.5 legend outside canvas. [V] 33 Sticks: unreadable x labels. |
| Reader cannot interpret an unusual chart even if correct | [V] Cotgreave 2026-05-18: animated slope chart (one line per year) rendered as intended but viewers did not understand it. Teaching-relevant: novelty forms need an explicit "how to read this" step. |
| Unit / off-by-one range errors | [S/C] No LLM-specific source read. Keep as checks because they are cheap and plausible (e.g. range(1, n) for n items). |

### 1.2 Layout errors (static and animated)

| Failure | Evidence |
|---|---|
| Overlapping text and shapes, misaligned text, inconsistent object sizes | [V] TheoremExplainAgent (ACL 2025, 2025.acl-long.332): most videos have "minor element layout issues"; Element Layout is the lowest metric for every agent tested (0.57-0.65 vs 0.76-0.92 for other dimensions; human-made videos scored higher on layout). Auto-metric vs human agreement on layout is only moderate (Spearman 0.42). |
| Label-equation collisions, occluded annotations, elements outside the viewport | [V] SGA (EMNLP Findings 2026, 2607.18116): Code2Video scenes show these; a VLM critic partially fixes but "occasionally introduces new regressions", e.g. pushes bars out of canvas. Deterministic AABB overlap + canvas-boundary checking beat the VLM critic (SGA won 93.3% of overlap pair judgments vs raw; 73.3% over VLM critic on canvas violations; n small: 25 participants). SGA also shows pixel-level VLM scores do **not** correlate with geometric spatial scores (|rho| <= 0.20). Over-correction hazard: VLM critic scored 3.6-3.8 readability on scenes with *intentional* overlap vs 5.8-6.3 for raw. |
| Free-form coordinates are the root cause | [V] Code2Video (2510.01174): LLMs/VLMs "fail to provide actionable feedback due to limited spatial awareness"; a 6x6 anchor-grid prompt lifted aesthetic score (AES avg) from 50.0 (no anchors) to 74.2; self-directed placement 53.1; 8x8 grid worse than 6x6 (clutter). |
| Slide layout: wrong aspect ratio, whitespace, collisions, imbalance | [V] AeSlides (2604.22840): trained small model GLM-4.7-Flash; aspect-ratio compliance 36% -> 85%, collisions -43%, whitespace -44%, imbalance -28% via verifiable layout rewards. Implies untuned small-model baseline aspect compliance of 36% on their setup. |
| End-to-end generation causes execution failures, overlap and inter-frame inconsistency | [V] ALGOGEN (2605.12159): Manim-direct 82.5% success vs 99.8% when the LLM only emits a validated trace and a deterministic renderer lays out. |

### 1.3 Math / content correctness errors

| Failure | Evidence |
|---|---|
| Explanation is wrong and the visual exposes it | [V] TheoremExplainAgent: visual explanations exposed reasoning errors text hid (chain-code example applied incorrectly). Success rates in the paper: o3-mini 93.8% overall success on long videos, but success needs retries (hard theorems: 3% first attempt -> 96% after 5 attempts). So: validate and retry. |
| Algorithm state shown does not follow the algorithm | [V] ALGOGEN motivation (Code2Video-style generation must simulate the algorithm and render at once, which induces hallucination). Fix: run real code to produce the trace. |
| API hallucination (non-existent Manim classes, deprecated methods, GL/CE mixing) | [V] ManiBench (2603.13251): syntactic hallucination examples (MCircle, apply_matrix). Pilot benchmark, 12 problems. |
| Visual-logic drift: code runs but the animation omits the causal element (gradient-descent dot never moves; derivation steps missing; timing wrong) | [V] ManiBench definition and example. |

### 1.4 Teaching (pedagogy) errors

| Failure | Evidence |
|---|---|
| Text-heavy or low-engagement output, weak sequencing vs human experts | [V] Code2Video: professional videos "still lead in storytelling, nuanced sequencing, and explanatory depth"; the paper's own Planner improves Logical Flow and Aesthetics but "limitations remain" in Attractiveness and Visual Consistency. |
| Over-novelty / unexplained encoding | [V] Cotgreave 2026-05-18 (above). |
| Wrong reveal order, too much at once, no predict step, jargon | [C] I found **no** paper measuring these for LLM agents. These checks are derived from learning-science convention (worked examples, predict-observe-explain, segmenting) and from the layout evidence that density causes collisions (Code2Video 8x8 grid clutter). Flag as unvalidated hypotheses; instrument them to learn thresholds from our own learner data. |
| Invented derived numbers in narration | [V] 33 Sticks and Cotgreave above. |

### 1.5 Animation errors

| Failure | Evidence |
|---|---|
| Elements teleport / jitter across frames; inconsistent object identity or size | [V] ALGOGEN ("layout jitter/overlap", "inter-frame inconsistencies"); TheoremExplainAgent "inconsistent sizes". Visual Consistency auto-metric correlates only 0.17 with human, so do not trust VLM scoring for this; use scene-graph diffs instead. |
| Missing intermediate steps | [V] ManiBench visual-logic drift. |
| Animation overruns the narration/step budget | [C] Not found in literature. |

### 1.6 3D errors (occlusion, camera, depth)

I found no paper that characterises LLM-generated *explainer* 3D failures specifically. Closest [S]: "3D Primitives are a Spatial Language for VLMs" (arXiv 2605.12586, snippet only: VLMs can emit code with correct counts/classes/approximate positions yet fail at simpler spatial tasks) and WorldAuditBench (2609.40325, snippet only: floating objects, objects inconsistent). Checks in Section 3 for 3D are therefore [C]: standard graphics geometry tests (frustum, ray occlusion, intersection, depth ambiguity), and SGA's AABB idea ported to 3D.

### 1.7 Frequency / severity summary (what is actually quantified)

| Number | Source | Caveat |
|---|---|---|
| Element-layout is the weakest dimension in every tested agent (0.57-0.65/1) | TheoremExplainAgent [V] | Frontier 2025 models; LLM-judged |
| Unconstrained placement AES 53 vs 6x6 anchors 74-83 | Code2Video [V] | GPT-4.1 ablation |
| Slide aspect-ratio compliance 36% before RL | AeSlides [V] | One small model |
| Manim end-to-end 82.5% success vs 99.8% with trace+renderer | ALGOGEN [V] | LeetCode 200 tasks |
| MatPlotBench: visual feedback +7.7 pts GPT-4 (53.4 -> 61.2 with full agent; 48.9 direct) | MatPlotAgent [V] | GPT-4V critic |
| LLM principle-violation detection F1 0.68-0.72 best; < 0.10 on subtle ones | 2602.20084 [V] | Synthetic Vega-Lite |
| ChatGPT-4 chart-type correct 19/24; stochastic repeat: failures repeat, successes mostly stable | 2403.06158 [V] | 2023 models |
| Severity ranking by detectability (humans catch overuse of colour; "almost never" catch non-additive stacking, hard-coded wrong KPI) | Flint post [V, opinion]; Cotgreave [V] | Anecdote |

Take-away for severity: the **dangerous** failures are the silent ones (wrong KPI value, stacked ratios, dates parsed wrong, alphabetical month order with 1-12 labels), because polished styling suppresses scrutiny. Layout failures are the most *frequent*. Unsorted bars is mid-severity, high-frequency by Govind's observation but unmeasured in literature.

## 2. Sorting rule (explicit, as requested)

Rule **SORT-1** (applies to bar / column / lollipop / dot plots with a nominal category axis):
- If categories are **nominal** (countries, products, algorithms, students) and the task is comparing magnitudes: sort by value descending (horizontal bars: largest at top). Auto-fix.
- Do NOT sort when the category axis is:
  1. **Temporal** (years, months, dates, versions): keep chronological order. Alphabetical month sort is a known failure (Cotgreave).
  2. **Ordinal** with an intrinsic order (Likert scale, age bands, grade A-F, size S/M/L, severity levels, education level): keep the natural order.
  3. **Binned numeric** (histogram bins, income brackets): keep numeric order.
  4. **Sequential/positional by meaning**: pipeline stages, funnel steps, algorithm steps or loop index, array indices, layers of a network, periodic-table order.
  5. **Spec-pinned**: `sort: "as_given"` set by the author because the order *is* the lesson (e.g. teaching bubble sort: array positions must not be sorted).
  6. **Grouped/stacked/small multiples**: sort groups by one named key (total or a chosen series) consistently across panels; do not sort each panel independently.
  7. **"Other"/"Rest" bucket**: always last regardless of value.
- Require the generator to declare `axis_kind: nominal | ordinal | temporal | positional` per category axis. The validator then needs no guessing; if undeclared, infer `temporal` from date-like labels/month names, `ordinal` from a small dictionary (low/medium/high, S/M/L, Likert strings, A-F), else nominal, and mark "inferred" so severity drops to WARN.

## 3. Automated checks

Inputs: **SPEC** = JSON scene spec / scene graph (preferred; deterministic, cheap); **IMG** = rendered screenshot; **RUN** = executing code/DOM. Severity: BLOCK (reject/never show), FIX (auto-repair then re-check), WARN (log, show if repaired budget exhausted). "Repair hint" is written to be pasted to a weak LLM verbatim.

Assumed spec fields (adapt to the real schema): `chart.type`, `data[]`, `encoding.x/y/color/size`, `axis.kind`, `axis.domain`, `axis.baseline`, `axis.unit`, `series[]`, `legend`, `title`, `labels[]` with `bbox`, `elements[]` with `bbox/z/id`, `steps[]`, `camera`, `objects3d[]`.

### 3.1 Data-encoding

| ID | Name | Input | Rule | Threshold | Sev | Action | Repair hint |
|---|---|---|---|---|---|---|---|
| D1 | bar-sort | SPEC | SORT-1 above; bar/lollipop/dot chart with nominal axis and values not monotonic | any inversion in order | FIX | auto-fix (sort descending; Other last) | "Sort the bars by value, largest first, unless the categories are dates, ordered levels, or steps in a sequence." |
| D2 | temporal-order | SPEC | Temporal/ordinal axis must be in natural order; labels not alphabetical when month/day names | any inversion | FIX | auto-fix | "Order these labels by calendar/natural order, not alphabetically." |
| D3 | bar-zero-baseline | SPEC | bar, column, area, stacked: y domain min must equal 0 (log scale forbidden for bars) | domain_min != 0 | BLOCK (non-zero) | reject; auto-fix to 0 | "Start the bar axis at 0. If differences look tiny, switch to a dot plot or show the difference directly." |
| D4 | line-baseline-note | SPEC | line/dot chart may use non-zero baseline only if `axis.baseline_justified` is set and visibly labelled | non-zero without flag | WARN | add axis-break note or reject | "Say on the chart that the axis does not start at 0, or start at 0." |
| D5 | dual-axis | SPEC | two y axes in one plot | any | BLOCK | reject | "Use two small charts stacked, or index both series to 100. Do not use two y axes." |
| D6 | chart-type-fit | SPEC | decision table: part-to-whole (<=5 parts, sums to 100%) -> bar or stacked bar (pie allowed); trend over ordered x -> line; correlation of two numerics -> scatter; distribution -> histogram/box; ranking -> sorted horizontal bar; category + category + value -> heatmap. Line chart with nominal x = violation; scatter with nominal axes = violation; bar with continuous numeric x of > 20 unique values = violation | table lookup | BLOCK | reject; suggest type | "This data is {nominal x, one number}: use a horizontal bar chart. Use a line only when x is time." |
| D7 | pie-cardinality | SPEC | pie/donut: slices <= 5 (hard cap 7), values nonnegative, sum within 1% of 100% (or declared total), no 3D | slices > 5 -> WARN, > 7 -> BLOCK | BLOCK | auto-fix: group tail into "Other" then re-check; else switch to bar | "Merge the smallest slices into one 'Other' slice so there are at most 5, or draw a bar chart." |
| D8 | stack-additivity | SPEC | stacked bar/area only if `measure.additive == true`; fields typed ratio/mean/rank/percentage-of-different-bases forbidden | not additive | BLOCK | reject | "Do not stack ratios or averages. Use grouped bars or separate panels." |
| D9 | encoding-cardinality | SPEC | colour categories <= 8 preferred, hard cap 10; shape <= 6 (Draco: 8); ordinal <= 30 | >10 colour categories | BLOCK | auto-fix: top-N + Other, or facet | "Show only the 8 most important categories in colour; direct-label the rest or group as 'Other'." |
| D10 | size-negative | SPEC | size encoding with any negative value | any | BLOCK | reject | "Don't size marks by values that can be negative; use colour (diverging) or position." |
| D11 | colormap-class | SPEC | quantitative ordered data -> sequential perceptually-uniform map (viridis family); diverging only if a meaningful midpoint is declared and centred on it; categorical -> qualitative palette; ban jet/rainbow/hsv; colour must not encode order for nominal data | colormap not in allow-list | FIX | auto-fix to allow-list | "Use the 'viridis' scale for ordered numbers; use two hues meeting at zero only for above/below a midpoint." |
| D12 | cvd-safe | SPEC+IMG | simulate deuteranopia/protanopia/tritanopia; pairs of series colours must stay distinguishable (CIEDE2000 dE >= 10 under simulation) or series must also differ by direct label / marker / dash | dE < 10 | FIX | auto-fix palette (swap in Okabe-Ito); add direct labels | "Pick series colours from the safe palette and label lines directly at their ends." |
| D13 | contrast | SPEC+IMG | text vs background contrast (WCAG) >= 4.5:1 (>= 3:1 for large text and graphical marks vs background) | below | FIX | auto-fix colour | "Make this text darker/lighter so it is easy to read on its background." |
| D14 | legend-match | SPEC | every encoded series/colour has a legend entry or a direct label; every legend entry maps to data; legend labels equal series names; colours in legend equal mark colours | any mismatch | BLOCK | auto-fix: regenerate legend from encodings | "Add a label for every colour used, using the exact series name." |
| D15 | title-axes-units | SPEC | chart title (states the takeaway or what is measured), axis titles, and units present for every quantitative axis; unit string non-empty and consistent between axis, tooltip, and text | any missing | FIX | send back for fill | "Give this axis a title like 'Revenue (USD millions)'." |
| D16 | label-fits | SPEC+IMG | category tick labels: no overlap in rendered bbox (AABB intersection area == 0); if > 6 categories or longest label > 12 chars use horizontal bars; rotate max 45 degrees else switch orientation; font >= 12 px (>= 14 px for projected/teaching) | any overlap | FIX | auto-fix: swap to horizontal, wrap, thin ticks | "Flip the chart so the bars are horizontal and the labels are on the left." |
| D17 | data-provenance | SPEC | every number displayed in text, KPI tile, annotation, or label must be (a) a field in `data` or (b) computed by an expression in the spec; compare shown value to recomputed value | mismatch > 0.5% relative, or literal with no source | BLOCK | reject; recompute from data | "Don't type numbers by hand. Reference a data field or write the formula, and the renderer will fill the value." |
| D18 | claim-vs-data | SPEC | annotations with claims ("peak in 2008", "highest", "doubled", "+43%") parsed into structured assertions (`argmax`, `ratio`, `delta`) and re-evaluated on the data | assertion false | BLOCK | reject or regenerate text from computed value | "State the claim using the computed value: peak = {argmax(year)}." |
| D19 | data-integrity | SPEC | rows non-empty, no NaN/null plotted as zero, no duplicate category keys, values within declared physical range, count of marks == count of rows (after declared aggregation) | any | BLOCK | reject | "The chart has {k} bars but your data has {n} rows. Plot every row or say which were grouped." |
| D20 | range-off-by-one | SPEC | declared domain covers all data (min(domain) <= min(data), max(domain) >= max(data)); integer ranges: expected count n equals len(range); x-ticks include first and last data point | any | FIX | auto-fix domain | "Make the axis cover all the data, from the smallest to the largest value." |
| D21 | axis-type | SPEC | integer/string dates declared as temporal and parsed; nominal field not on continuous axis; years not formatted with thousands separators | type vs inferred type conflict | FIX | auto-fix type and format | "Treat this column as a date: parse YYYYMM into a real date." |
| D22 | dynamic-range | SPEC | if max/min > 100 across compared bars or series, require log scale (lines, scatter only) or separate panels; if series on one axis differ by > 20x, small ones are unreadable | ratio > 100 | WARN | suggest facet | "Show these on separate panels; one is 100x bigger than the other." |
| D23 | consistent-scales | SPEC | small multiples / paired panels share axis domains unless `independent_scale` is declared and labelled | mismatch | FIX | auto-fix | "Use the same y range on all these panels." |
| D24 | 3D-decoration | SPEC | chart.type contains 3D bars/pies/exploded, shadows, gradients on marks | any | BLOCK | reject | "Draw a flat 2D chart." |
| D25 | clutter-budget | SPEC | non-data ink: gridlines max light grey, no chart junk; max annotations <= 3 per chart; max 2 emphasis colours | over budget | WARN | auto-trim | "Keep one highlight colour and grey for everything else." |
| D26 | direct-vs-legend | SPEC | <= 4 series: direct label preferred over legend | | WARN | suggestion | "Write the series name at the end of each line." |
| D27 | emphasis | SPEC | takeaway chart has exactly one highlighted series/bar matching title claim | | WARN | | "Colour the bar your title talks about; grey the others." |

### 3.2 Layout (2D, slides, scene frames)

| ID | Name | Input | Rule | Threshold | Sev | Action | Repair hint |
|---|---|---|---|---|---|---|---|
| L1 | canvas-bounds | SPEC (bbox) | every element's bbox inside viewport minus safe margin | 100% inside, margin >= 3% of dimension | BLOCK | auto-fix: clamp/scale to fit | "Shrink or move this so it fits inside the frame." |
| L2 | overlap | SPEC (AABB, SGA-style) | pairwise bbox intersection among text-text, text-shape, label-mark; allow-list for intended overlays (`overlay: true`, e.g. highlight box behind text, label on bar) | intersection area / smaller bbox > 5% for text-text, > 15% for text-shape | BLOCK | auto-fix: push apart along min-translation vector; else re-layout | "Move label B below label A; leave a gap of at least 0.2 units." |
| L3 | text-measure | SPEC | measured text width/height from font metrics fits its container; no ellipsis/overflow/clipping; wrapped line count <= 3 | overflow > 0 | FIX | auto-fix: wrap, shrink to min size, else shorten | "Shorten this text to at most {n} words." |
| L4 | min-font | SPEC | body >= 18 px at 1080p-equivalent for video/teaching, >= 12 px in dense chart; title larger than body by >= 1.25x | below | FIX | auto-fix scale | "Make the text larger." |
| L5 | grid-snap | SPEC | positions must be anchors from a named grid (Code2Video: 6x6 beats free-form 74 vs 53 AES); free coordinates only inside a container | off-grid | WARN | snap | "Place this object in cell 'B3' or span 'A1-C3'." |
| L6 | density | SPEC | elements per scene <= 7 +/- 2 distinct items (excl. gridlines/ticks); text words per scene <= 40 (video) | over | WARN->BLOCK at 1.5x | split into steps | "Split this into two steps; show the first three things first." |
| L7 | whitespace-balance | SPEC | share of canvas empty between 25% and 65%; centre-of-mass within 15% of canvas centre (or declared layout) | outside | WARN | rebalance | "Make the main chart larger and centre it." |
| L8 | alignment | SPEC | siblings in a row/column share baseline/left edge within 2 px; equal gaps | deviation > 2 px | FIX | snap | "Align these items on one line." |
| L9 | aspect-ratio | SPEC | output matches declared ratio (AeSlides: 36% baseline compliance for a small model) | mismatch | BLOCK | rerender | "Use a 16:9 canvas." |
| L10 | z-order / occlusion 2D | SPEC | text must have higher z than shapes it overlaps; annotations not covered by later elements | any covered text | BLOCK | auto-fix z | "Bring labels in front of the shapes." |
| L11 | pixel-blank | IMG | image not blank/uniform (stddev of luminance < threshold), no giant solid area, not all-black | stddev < 5 | BLOCK | rerender | "The picture is empty. Check that you called the draw function." |
| L12 | img-vs-spec | IMG+SPEC | OCR text in screenshot ⊇ text in spec (so clipped/hidden text is detected); count of OCR digits vs spec numbers | recall < 95% | WARN | send to repair | "These labels do not show on screen: {list}. Move or shrink so they appear." |

### 3.3 Math / correctness

| ID | Name | Input | Rule | Threshold | Sev | Action | Repair hint |
|---|---|---|---|---|---|---|---|
| M1 | recompute | SPEC+RUN | any equation, derived quantity or plotted function re-evaluated with sympy/numpy from source expression; compare to displayed values | rel. error > 1e-3 (or exact for ints) | BLOCK | regenerate from tool | "Compute this with code, don't write the number yourself." |
| M2 | latex-parse | SPEC | every LaTeX/MathTex string compiles; no unmatched braces; no raw unicode in math mode | compile error | BLOCK | auto-retry w/ error | "This formula fails to compile: {error}. Fix the LaTeX." |
| M3 | function-plot-domain | SPEC | f(x) sampled at >= 200 points; no NaN/inf plotted as lines across discontinuities; asymptotes clipped; y-range auto-chosen from percentiles not extremes | any | FIX | auto-fix | "Break the line at the jump; clip the y-axis to [-10, 10]." |
| M4 | trace-from-code | RUN | algorithm/animation state sequences come from executing real code (ALGOGEN: 99.8% vs 82.5% success); each step state must equal the code's state | any diff | BLOCK | regenerate step | "Don't draw the array by hand; use the tracker's output for step {i}." |
| M5 | api-allowlist | SPEC/code | only whitelisted primitives; unknown class/method names rejected before render (ManiBench syntactic hallucination) | any unknown | BLOCK | retry with list | "Use only these components: {list}." |
| M6 | scale-consistency | SPEC | mathematical geometry: unit circle radius == 1 on both axes, equal aspect for geometry; triangles drawn satisfy stated lengths/angles within 1% | deviation | BLOCK | auto-fix | "Use equal x and y scale so the circle is round." |
| M7 | units-dimension | SPEC | quantity + unit dimension check (pint); axis unit equals data unit; no mixing percent and fraction | mismatch | BLOCK | reject | "The axis says % but values are 0-1. Multiply by 100 or change the label." |
| M8 | sum-constraints | SPEC | parts summing to a declared total (probabilities = 1, percentages = 100) | within 1e-6 abs for probs, 0.5 for % | BLOCK | reject | "These probabilities must add to 1; recompute." |

### 3.4 Teaching

All [C]; no LLM-specific measurements exist. Treat as hypotheses and log violations vs learner outcomes.

| ID | Name | Input | Rule | Threshold | Sev | Action | Repair hint |
|---|---|---|---|---|---|---|---|
| T1 | step-dependency order | SPEC (steps with `uses[]`/`introduces[]`) | every symbol/term/object a step uses must have been introduced in an earlier step; steps topologically sorted | any use-before-define | BLOCK | auto-reorder if DAG valid | "Introduce 'slope' before step 4 uses it, or move step 4 after step 2." |
| T2 | one-idea-per-step | SPEC | new items introduced per step <= 3 (new objects + new terms + new equations) | > 3 | FIX | split step | "Split: show only the axes now; add the curve in the next step." |
| T3 | predict-step | SPEC | for concept scenes with a claim: a `predict`/`question` step before the reveal of the result, at most one reveal per predict | missing | WARN (BLOCK for "learn" mode) | insert | "Add a step that asks the learner what will happen, before showing it." |
| T4 | reveal-before-claim | SPEC | a claim/annotation must not appear before its supporting data is on screen | violation | BLOCK | reorder | "Show the data first, then the sentence that interprets it." |
| T5 | jargon | SPEC | words not on the learner's known list or defined within previous 2 steps; reading level (e.g. Flesch-Kincaid) <= learner grade + 1 | > 2 undefined terms per step | WARN | rewrite | "Replace 'heteroscedasticity' with 'spread changes with x' or define it first." |
| T6 | text-budget | SPEC | caption <= 20 words per step, one sentence per step in animations | over | FIX | truncate/split | "Say it in one short sentence." |
| T7 | focus | SPEC | every step has exactly one `focus` target (highlight, arrow, zoom); other elements dimmed | none/multiple | WARN | add | "Highlight the thing this sentence is about." |
| T8 | representation-fit | SPEC | concept-to-visual lookup (e.g. distribution->histogram; process->flow; before/after->side-by-side with shared scale) | mismatch | WARN | | "For comparing before and after, draw both on the same axis." |
| T9 | readability-unfamiliar-form | SPEC | non-standard chart forms (slope per year, Sankey, chord, radar) require a `how_to_read` step first (Cotgreave anecdote) | missing | WARN | insert | "Add a first step: 'Each line is one year; read left to right.'" |
| T10 | check-for-understanding | SPEC | a retrieval check (question) at least every N=3 steps or end of scene | missing | WARN | | "End with one quick question about the main idea." |

### 3.5 Animation

| ID | Name | Input | Rule | Threshold | Sev | Action | Repair hint |
|---|---|---|---|---|---|---|---|
| A1 | persistence | SPEC | object ids stable across steps; an element's size changes only if the step declares a transform; no teleport (position delta > 15% canvas without `move` animation) | any | FIX | interpolate or declare | "Move the dot to the new place with an animation instead of redrawing it." |
| A2 | timing | SPEC | each animation 0.4-2 s; wait >= 0.5 s after reveal of new info; step duration >= reading time (words / 3 per second + 1 s); total per step <= 8 s | outside | FIX | auto-retime | "Hold this on screen for at least {t} seconds." |
| A3 | simultaneity | SPEC | max 2 independent moving things at once (excluding declared groups) | > 2 | WARN | stagger | "Show A first, then B." |
| A4 | causal-motion | SPEC+RUN | for each declared process (e.g. gradient descent update) the moving object's positions must follow the state sequence (ManiBench drift; example: dot never moves) | state sequence not reflected | BLOCK | regen | "The dot must move to the new point at each update." |
| A5 | end-state-equals-static | SPEC | final animation frame equals the static spec of that step (lets us reuse static checks D*/L* on the final state, and on each keyframe) | diff | BLOCK | | "After the animation, the picture should match the diagram for step {i}." |
| A6 | reduced-motion | SPEC | motion has a static alternative; no flashing > 3 Hz | | BLOCK (flash) | | "Remove blinking; use a colour change that stays." |

### 3.6 3D

All [C] unless noted.

| ID | Name | Input | Rule | Threshold | Sev | Action | Repair hint |
|---|---|---|---|---|---|---|---|
| R1 | in-frustum | SPEC | every `key` object's bbox corners project inside viewport with >= 5% margin; object size on screen between 5% and 80% of frame | outside | BLOCK | auto-fix: dolly/fov fit | "Move the camera back so the whole {object} is visible." |
| R2 | key-occlusion | SPEC (ray cast) | for each key object and each label anchor, sample 9 points; visible fraction >= 80% from camera (rays hit it first) | < 80% visible | BLOCK | auto-fix: orbit camera (search over azimuth/elevation) | "Rotate the camera so the {object} is not hidden by {blocker}." |
| R3 | interpenetration | SPEC | non-intended mesh/AABB intersections between sibling objects > 5% volume (excl. declared contact) | over | WARN | separate | "Leave a gap so the two shapes don't pass through each other." |
| R4 | camera-sanity | SPEC | camera not inside any object; up-vector not near view direction (gimbal flip); elevation in [10, 80] degrees for explanatory scenes; fov 30-60; near/far plane enclose scene | outside | BLOCK | clamp | "Use a camera slightly above and in front: elevation 25 degrees." |
| R5 | depth-ambiguity | SPEC+IMG | 3D data (e.g. scatter) shown with only perspective and no depth cue: require axes with ticks, ground grid/drop lines, shading or an orthographic multi-view companion; avoid 3D when 2D can show it (3D bar/pie banned D24) | no cue | WARN | add cues or switch to 2D | "Add a floor grid and thin lines from points to the floor." |
| R6 | axis-labels-3d | SPEC | labels always face camera (billboard), not mirrored/behind; text size on screen >= 12 px | | FIX | | "Make labels face the viewer." |
| R7 | lighting | IMG | no pure black (luminance < 5) objects, no clipped highlights across > 10% of an object | | WARN | add ambient | "Add soft light so no surface is black." |
| R8 | camera-motion | SPEC | angular speed <= 30 degrees/s; no motion during reading step; return to canonical view available | | WARN | | "Rotate slowly, and stop while explaining." |
| R9 | z-fight | SPEC | coplanar faces within 1e-3 | any | FIX | offset | "Lift the grid slightly above the floor." |
| R10 | scale-reference | SPEC | physical scenes include a scale/unit reference; mixed units rejected | | WARN | | |

### 3.7 Run-level gates (cheap, run first)

| ID | Name | Input | Rule | Sev | Repair hint |
|---|---|---|---|---|---|
| G1 | schema-valid | SPEC | JSON schema validation (grammar-constrained decoding if available) | BLOCK | "Fix: {schema error path}." |
| G2 | render-ok | RUN | exits 0, no console errors, nonblank (L11), within time budget | BLOCK | "The code failed with {error}. Fix only that." |
| G3 | no-hardcoded-literals | SPEC | numeric literals in text fields must pass D17 | BLOCK | |
| G4 | regression-guard | SPEC | after any repair, rerun all checks; reject repair if new BLOCKs appear (VLM critics add regressions: SGA, 2602.20084 CR ~0.72) | BLOCK | "Your edit broke {check}; undo and try a smaller change." |

## 4. Techniques worth stealing, ranked for small models

Ranked by (expected benefit for a small model) x (cost to adopt in our stack). Evidence tags as above.

1. **Declarative constrained spec instead of free-form code, plus deterministic renderer** (Vega-Lite-like JSON, grammar-constrained decoding). ALGOGEN: LLM emits tracker/trace, renderer lays out: 99.8% vs 82.5% success [V]. Removes API hallucination, free coordinates, and most layout bugs by construction. Also what makes checks D*/L* possible. Highest value.
2. **Declare semantics, let the system choose mechanics.** Field types (nominal/ordinal/temporal), additivity, units, `axis_kind`. Prevents axis-type, stacking and sorting errors [V Flint post; vendor-biased]. Our sort rule depends on it.
3. **Deterministic geometric verifier in the loop, not a VLM critic for layout.** SGA: AABB checks beat a VLM critic and avoid regressions and over-correction [V]; pixel-level VLM scores don't correlate with geometric correctness [V].
4. **Anchor/grid placement vocabulary.** Code2Video 6x6 grid: AES 50 -> 74 [V]; finer grid hurts. Small models are bad at continuous coordinates; give them named cells and slots.
5. **Execute-and-validate, error-guided repair with the check message** (ALGOGEN repair prompt; MatPlotAgent self-debug max 3 iterations [V]). Cap iterations at 3, always feed the exact failing check + repair hint.
6. **Compute numbers with tools, never write them** (D17/M1). Answers the most dangerous practitioner failures [V 33 Sticks, Cotgreave].
7. **Plan then code** (query expansion / storyboard). MatPlotAgent query expansion and Code2Video Planner [V]. Gains are on correctness and logical flow; good for teaching order (T1-T4).
8. **Visual feedback loop (render -> VLM critique -> revise)**: MatPlotAgent visual feedback +~7.7 pts with GPT-4V [V]; VisPath says structured plot-based feedback beat binary execution signals [V]. Caution: needs a capable VLM (costly for small models), regresses layout [V SGA]. Use only for what geometry can't verify (overall clarity, "does the chart answer the question") and only after deterministic checks pass.
9. **Multi-path candidate generation + selection** (VisPath: even without feedback beats baselines [V]). Cheap with a small model: sample 3, run the checker, pick the one with fewest violations. Our checker becomes the verifier: no need for a verifier model.
10. **Rule-prompt checklist in the generation prompt** (Draco-derived principles as natural language). 2602.20084 shows LLMs fix well when told the rule (86-94% enforcement) but detect poorly (F1 < 0.1 on subtle ones) [V]. So: put short rules in the *generator* prompt and implement detection in *code*, never ask a small model to detect.
11. **Chart-type decision table** (D6) as lookup in code, with the model only picking intent. [C], strongly supported by 19/24 vs failures on exotic forms [V 2403.06158].
12. **Exemplar retrieval** (few-shot of validated specs per chart type). ChartCoder/ChartMimic-style and PlotGen retrieval feedback [S]; I did not read results. Likely good for small models; treat as untested here.
13. **Self-consistency / reflection**: ChartMimic shows GPT-4o improves via self-reflection [V abstract text]; weaker for small models; lower priority than 9.
14. **Verifiable-reward fine-tuning** (AeSlides: small model aspect compliance 36 -> 85%, collisions -43% with 5K prompts [V]). Our checks are exactly verifiable rewards; this is the long-term play if we fine-tune.
15. **Verifier model / LLM judge**: lowest for small models. LLM judges lenient/inconsistent (Krippendorff alpha 0.2-0.5; auto-metric vs human 0.14-0.42 for several dimensions [V TheoremExplainAgent]). Keep for tie-breaks and "does it teach" only.
16. **Charts-of-Thought structured extraction prompt** (2508.04842) improves *reading* charts [S]; useful if we build a screenshot-based reader to cross-check D17, unverified here.

Also measure: **T10** build a regression suite of 30-50 prompts targeting each check (seeded with the failures in Section 1), run per model, log pass rate before and after repair. It is the only way to get small-model frequencies, which the literature lacks.

## 5. Top 25 checks, prioritised

Priority = severity of harm x observed/likely frequency x ease of deterministic implementation. P1 = ship first.

| Rank | ID | Check | Why first | Action | Evidence |
|---|---|---|---|---|---|
| 1 | G1/G2 | schema valid + renders + non-blank | prerequisite for everything; invalid code is VisEval I1 | reject, retry w/ error | V |
| 2 | D17 | every displayed number traces to data/formula | silent, high-harm; hard-coded wrong KPIs | reject | V |
| 3 | D18 | claims (peak, max, +x%) re-evaluated | same blog evidence; cheap with argmax/ratio | reject/regenerate text | V |
| 4 | L1 | everything inside canvas | most common layout fail | auto-fix | V |
| 5 | L2 | text/shape overlap (AABB) | most common layout fail; deterministic beats VLM | auto-fix | V |
| 6 | D1 | sort nominal bars by value | Govind's observation; SORT-1 | auto-fix | V (sort fail), C (default rule) |
| 7 | D2 | temporal/ordinal natural order | alphabetical months bug | auto-fix | V |
| 8 | D3 | bar baseline = 0 | classic misleading | reject/fix | V (detection), C |
| 9 | D14 | legend/colour match | VisEval legality | auto-fix | V |
| 10 | D19 | mark count = row count; no null-as-zero | hallucinated/dropped data | reject | V (grouped bars dropped elements) |
| 11 | D6 | chart type vs data shape | wrong-type fail | reject w/ suggestion | V |
| 12 | D16 | label overlap / fit; horizontal bars for long labels | recurring readability | auto-fix | V |
| 13 | D8 | no stacking non-additive | "almost never caught" | reject | V (opinion) |
| 14 | D21 | axis type / date parsing | silent | auto-fix | V (vendor) |
| 15 | D15 | title, axis titles, units | misleading-chart list item #2/#6 | send back | V |
| 16 | D5 | no dual axis | classic misleading | reject | V |
| 17 | D7/D9 | pie slices <= 5; colour cardinality <= 8-10 | readability | auto-fix | V (Draco), C |
| 18 | D11/D12/D13 | colormap allow-list, CVD, contrast | cheap, objective | auto-fix | C |
| 19 | L3/L4 | text fits & min font | video legibility | auto-fix | V (layout weakest) |
| 20 | T1 | no use-before-define in steps | main teaching-order error | reorder | C |
| 21 | T2/L6 | one idea per step; density cap | collisions and overload | split | V (clutter), C |
| 22 | M1/M4 | recompute math; trace from real code | wrong explanations | regenerate | V |
| 23 | A1/A4 | object persistence; causal motion | drift, teleport | fix/regen | V |
| 24 | T3 | predict step before reveal (learn mode) | learning design | insert | C |
| 25 | R1/R2/R4 | 3D: in-frustum, key-object visibility, camera sanity | 3D basics | auto-fix camera | C |

Suggested rollout: week 1 = rows 1-10 (all pure-spec, no rendering needed except G2); week 2 = 11-19 plus screenshot checks (D12, D13, L12, L11); week 3 = teaching/animation/3D. Always run G4 (regression guard) once any auto-fix exists.

## 6. Source list

Verified (read):
- VisEval, arXiv 2407.00981 (TVCG 2024): https://arxiv.org/abs/2407.00981
- MatPlotAgent, arXiv 2402.11453 (ACL Findings 2024)
- TheoremExplainAgent, ACL 2025: https://aclanthology.org/2025.acl-long.332.pdf
- Code2Video, arXiv 2510.01174
- SGA geometric verification, arXiv 2607.18116 (EMNLP Findings 2026)
- ALGOGEN, arXiv 2605.12159 (ACL Findings 2026)
- ManiBench, arXiv 2603.13251 (pilot, 12 problems; small/preliminary)
- AeSlides, arXiv 2604.22840 (abstract only)
- VisPath, arXiv 2502.11140 (partial)
- ChartMimic, arXiv 2406.09961 (abstract/intro text only)
- Lo and Qu, misleading-chart detection, arXiv 2407.17291 (partial)
- "Do LLMs Understand Data Visualization Principles?", arXiv 2602.20084 (partial)
- "Are LLMs ready for Visualization?", arXiv 2403.06158 (partial)
- Cotgreave, "Hallucinations in AI Analytics": https://howtospeakdata.substack.com/p/hallucinations-in-ai-analytics-still ; "Chart makeovers... with an AI sting": https://chartchatlive.substack.com/p/chart-makeovers-with-an-ai-sting
- 33 Sticks, 3 LLMs data viz test: https://33sticks.substack.com/p/heres-what-happened-when-i-tested
- braindetox, Flint spec post (vendor-promotional): https://braindetox.kr/en/posts/flint_visualization_language_2026.html

Snippet only (not read; do not cite for numbers): Plot2Code, nvBench, ChartGPT, LIDA, Chat2Vis, PlotGen (2502.00988), ArtifactsBench (2507.04952), Charts-of-Thought (2508.04842), MisVisFix (2508.04679), "Making AI Agents Evaluate Misleading Charts without Nudging" (2602.05662), PPTAgent, 3D Primitives (2605.12586), WorldAuditBench (2609.40325); several practitioner guides surfaced by search (Axiv Tech dashboard UX mistakes, VizNow, harnez dashboard alignment, MasterPrompting review checklist, VizLearn).
