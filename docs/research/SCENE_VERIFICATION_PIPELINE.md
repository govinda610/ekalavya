# Scene Verification Pipeline for Generated Interactive 2D/3D Scenes

Research date: 2026-11-07. Scope: how Ekalavya can automatically verify an AI-generated interactive scene (DOM/SVG/Canvas/WebGL; sliders, step-through timelines) before a learner sees it.

Evidence labels used throughout:
- **[V]** verified: I fetched the primary source (paper/README/spec) in this session and read the text.
- **[S]** snippet-only: seen only in a search result or abstract; not read in depth.
- **[E]** my own engineering estimate or design judgment. These are not measured and need calibration (see section 6).

---

## 0. Bottom line

1. **The strongest evidence says: verify in the symbolic/geometric domain first, use a VLM second.** SGA (EMNLP Findings 2026) replaced a VLM critic with deterministic bounding-box analysis on the scene graph. Human raters preferred SGA output over the raw baseline in 84.4% of comparisons and over a VLM-critic variant in 65.0% [V]. SlidesGen-Bench found that computational layout metrics align with human judgment (Spearman about 0.85) better than standard LLM-as-judge baselines [V, from Figure 1 and abstract].
2. **Layout is the known weak spot of LLM-generated educational visuals.** TheoremExplainAgent reports that "most videos produced exhibit minor issues with visual element layout", and SGA notes element layout had the lowest score among its criteria even when factual accuracy was high [V].
3. **Ekalavya's setting (web DOM/SVG/Canvas) is easier than Manim's** for the deterministic stage: the browser hands us real geometry (`getBoundingClientRect`, SVG `getBBox`, computed styles) and a free accessibility tree. We do not need to reconstruct the scene graph by partial execution as SGA does.
4. **Automation cannot certify "a human could use this".** It can certify "no detectable defects of the classes we test for". Section 7 lists what remains unverifiable. The pipeline should therefore end with a tiered human gate plus a learner flag loop, not claim completeness.

---

## 1. Prior art

### 1.1 manimgx `inspect` [V: README + llms.txt]
- Source: https://github.com/academa-labs/manimgx and https://manimgx.academa.ai/llms.txt
- `manimgx inspect scene.py` runs the scene **without video**, prints the timeline and 2D layout problems (example given: "text over other text"), writes `<Scene>.storyboard.png` with problems outlined and numbered, and **exits 1 on problems**. Agents are told to "fix problems and inspect again".
- Samples play/wait endings by default; `-t 1.5,end` picks times. Pictures are chronological, six per sheet. Explicit caveat: **"Only sampled moments are checked."** 3D scenes get storyboard+timeline but **layout checks are skipped**.
- A secondary blog (explainx.ai, [S]) says inspect also catches objects drifting off screen. I did not verify that against the docs.
- Design lessons to copy: (a) non-zero exit code as the gate, (b) numbered outlines on a storyboard image so a VLM or human can refer to "problem 3", (c) sampling at segment ends rather than every frame. Lesson to avoid: 3D has no layout check, which is exactly where Ekalavya needs one.
- Its benchmark claim (90.6x faster than ManimCE) is a rendering-speed claim and irrelevant to verification quality.

### 1.2 TheoremExplainAgent / TheoremExplainBench [V: arXiv abstract 2502.19400, ACL 2025]
- 240 theorems, 5 automated metrics; o3-mini agent: 93.8% success rate, overall score 0.77.
- Finding relevant to us: layout issues are common and **multimodal explanations expose reasoning flaws that text-only explanations hide**. That supports rendering-then-checking rather than checking only the source code.
- Evaluation is VLM-as-judge on rendered video (per Code2Video/SGA descriptions of it). Per SGA, TEA "neglects spatial constraints" [V, SGA Fig. 1 caption].

### 1.3 Code2Video [V: arXiv 2510.01174 full-text partial read]
- Planner / Coder / Critic. The **Critic is a VLM with "visual anchor prompts"** to refine layout. Coder has "scope-guided auto-fix" for execution errors.
- Metrics: VLM-as-judge on five axes, each 0-100: Element Layout, Attractiveness, Logic Flow, Visual Consistency, Accuracy and Depth. Plus **TeachQuiz**: a VLM "unlearns" a topic then is quizzed after watching the video, measuring knowledge transfer. Claim: 40% improvement over direct code generation.
- Takeaways: the five-axis rubric is a usable starting rubric for our model stage. TeachQuiz is the closest thing in the literature to "does this teach", and is adaptable (see 3.4), but it is evaluated with a VLM, which inherits VLM blind spots.
- Weakness (per SGA, [V]): VLM critic feedback is "coarse, non-deterministic", needs full rendering, and "fails to resolve fine-grained clashes".

### 1.4 SGA + MVQS [V: ACL Anthology pdf 2026.findings-emnlp.454, read ~18k of 64k chars]
This is the most directly reusable prior art.
- **Method:** extract scene graph by partial execution; compute **AABB intersection** `I = max(0,dx) * max(0,dy)`; conflict if `I > eps` (eps=0). Severity from asymmetric coverage ratio `I/area`: HIGH > 0.30, MEDIUM > 0.10, else LOW. Compute **Minimum Separation Vector** (smallest axis-aligned shift to resolve) and feed it to the LLM as a fix hint. Refinement budget is a fixed n iterations.
- **Intent filter (important for false positives):** suppress overlaps that match intentional patterns: decorative enclosures, annotation pointers, explicit centering, container geometries, math braces. Overlaps mid-animation (0<t<1) are ignored; only overlaps at the **start/end resting frames** (t in {0,1}) are errors. Sampling K=11 frames.
- **MVQS** (rendering-free proxy), weights {spatial 0.5, layout 0.2, educational 0.3}. Spatial sub-score weights [overlap 0.50, canvas boundary 0.25, legibility 0.15, separation 0.10]. Legibility = fraction of objects above a minimum scale of 0.15 units. Density target: coverage in [0.10, 0.35]. Distribution: occupancy of a 4x3 grid. Labeling completeness = fraction of geometry objects with an associated label.
- **Results:** peak MVQS 73.11 (Code2Video + GPT-5.1), +16.1% relative over raw; improves MVQS in 7 of 8 backbone x pipeline configs; human preference 84.4% vs raw, 65.0% vs VLM critic.
- **Caveats [V]:** authors state MVQS is "a geometry-grounded engineering proxy rather than a direct substitute for human judgment". Absolute MVQS of 73 means even the best system is far from clean. A 16% relative gain is modest. The human study size was not read.

### 1.5 OmniManim / "See Before You Code" [V abstract: arXiv 2605.15585]
- Claims defects "cannot be reliably detected from the code alone and become apparent only after execution". Builds a render-feedback loop: shared scene state, **structured post-render diagnostics, localized repair**, plus a keyframe-layout planner with **interpolation-aware** bounding-box optimization to avoid mid-animation failures. Datasets: ManimLayout-1K, EduRequire-500. Ablation says the explicit visual plan (coarse spatial prior) is the main gain.
- Lesson: plan layout *before* code (an explicit layout spec the verifier can check against) and check interpolated frames, not just endpoints. This contradicts SGA's choice to ignore mid-trajectory overlaps; both are defensible (see 2.7 for how to reconcile).

### 1.6 AeSlides [V abstract: arXiv 2604.22840]
- Verifiable layout metrics used as RL rewards on GLM-4.7-Flash with 5K prompts: aspect-ratio compliance 36% -> 85%, whitespace -44%, element collisions -43%, visual imbalance -28%; human score 3.31 -> 3.56 (+7.6%), beating reflection-based agentic approaches and "edging out Claude-Sonnet-4.5". The paper argues heavy visual reflection "incurs high inference cost yet yields limited gains".
- Lesson: the metric list (aspect ratio, whitespace, collisions, balance) is a ready checklist for deterministic checks. Even an optimized system has residual collisions (-43%, not -100%), so a verifier cannot assume the generator is "mostly right".

### 1.7 SlidesGen-Bench [V: ACL pdf, abstract + intro]
- Computational aesthetics (harmony, engagement, usability, visual rhythm) from "cognitive and visual ergonomics formulas"; content fidelity via a **structured VLM extraction + question-answering "open-book exam"** rather than one monolithic judge prompt; reports Spearman about 0.85 vs human preference on a 1.5k-pair set (Slides-Align1.5k). Notes LLM judges suffer verbosity bias and reasoning failures.
- Lesson: decompose the model stage into extract-then-answer sub-questions with verifiable outputs, not "rate this 1-10".

### 1.8 GUI-defect detection with multimodal models [V abstract: arXiv 2604.19081]
- Closest evidence on VLM accuracy for layout defects in real UIs: with Set-of-Mark overlays aligning screenshots to widget elements plus chain-of-thought, app-level FPR 10.00% and FNR 11.11%; widget-occlusion F1 87.2% on 50 Android apps. Text truncation rose 184% in multi-window (narrow/split) settings vs full-screen, which supports a mandatory narrow-viewport pass.
- Use as a **ceiling estimate for VLM layout detection when it is given widget marks**: roughly 10% false positive and 11% false negative. Unmarked raw-screenshot VLM judging should be assumed worse [E; no direct number found]. A separate IC3SIS 2026 paper [S] claims VLMs alone "fail to detect minor UI" issues and combines accessibility metadata + OCR + VLM; I could not open it (paywalled), so treat as unverified.

### 1.9 Not found / honest gaps
- I did not find a published false-positive rate for VLMs judging *3D* scene clutter or occlusion.
- I did not find numbers for Generative Manim, VisEval, or ChartQA-style checks tied to layout QA; I did not research them in depth, so no claims are made.
- PPTBench (arXiv 2512.02624) [S] evaluates MLLM layout/design understanding; not read.

---

## 2. Deterministic checks (cheap, no model)

Run in a headless Chromium via Playwright against the built scene. All of these are standard browser APIs; thresholds are mine unless cited.

### 2.1 Execution health (reject on fail)
- Load page; capture `console` errors, `pageerror`, unhandled promise rejections, failed network requests (a scene must be self-contained; any external fetch fails the check), WebGL context-lost events. Fail on any error. Warnings logged, not failing.
- Timeout: first meaningful frame within 3 s; scene must reach "ready" state (we define a `window.__sceneReady` contract in the scene runtime).
- Determinism: load twice with a seeded clock/RNG and compare the first frame hash; flaky first frames indicate race conditions.

### 2.2 Geometry: containment, overlap, off-viewport
Source of boxes:
- DOM: `getBoundingClientRect()` for every element tagged by the scene runtime as a *scene object* (we should have the generator emit `data-role="label|shape|axis|equation|control"` and `data-id`, which makes everything below tractable).
- SVG: `getBBox()` / `getScreenCTM()` for transformed boxes. Note `getBBox` ignores stroke width and does not account for rotation; use `getBoundingClientRect` for rotated items.
- Canvas / WebGL: pixels have no scene graph. Two options: (a) require the generator to build on a **scene-graph abstraction** we own (Three.js `Box3` per object, project to screen with the camera, `Raycaster` for occlusion); (b) fall back to pixel-only checks. Strongly recommend (a); it is the single most important architectural decision for verifiability [E]. manimgx's own 3D scenes skip layout checks, which shows what happens without it [V].
Checks (adapted from SGA [V]):
- **Off-viewport / clipping:** any object box not inside `[0,W]x[0,H]` of the viewport, or clipped by an ancestor with `overflow: hidden` (compare box to ancestor's client rect). Also text with `scrollWidth > clientWidth` (text overflow). Reject at 0 tolerance except objects explicitly marked `data-offscreen-ok` (e.g. entering animations at t=0).
- **Pairwise AABB overlap** among text-bearing and shape objects: area `I`, coverage `rho = I / min(areaA, areaB)`. Severity as SGA: HIGH > 0.30, MEDIUM > 0.10, LOW else. Reject on any HIGH between two text objects, or text over non-container shape. Warn on MEDIUM. Use pair-pruning (sort-and-sweep or spatial grid); scenes have <500 objects so naive O(n^2) is fine.
- **Intentional-overlap allowlist:** do not flag label-inside-container, annotation-on-its-target, brace/arrow-over-target. Make this explicit through `data-contains` / `data-annotates="id"` attributes in the generator contract instead of SGA's keyword heuristics, which are fragile [E].
- **Occlusion by z-order:** for each text object, `document.elementsFromPoint` at 5 sample points (center + 4 inset corners); if the topmost element at a point is not the text or its allowed ancestors, flag as occluded. For 3D, ray-cast from camera to each label anchor.
- **Label-to-object proximity:** every label with `data-labels="targetId"` must be within `d_max` of the target's box (suggest 0.08 x min(viewport side), tune) and nearer to its target than to any other labelable object (nearest-neighbour test). This catches the classic "label drifts onto the wrong thing".
- **Text fit:** compare `scrollHeight/scrollWidth` vs `clientHeight/clientWidth`; check `Range.getClientRects()` count for unexpected wrapping on single-line labels; check for ellipsis truncation.
- **Minimum margin / safe area:** nothing within 2% of viewport edge unless marked full-bleed.

### 2.3 Readability
- **Min font size:** computed `font-size` (after any CSS/SVG transform scale, i.e. effective on-screen size). Suggest >= 12 px for annotations, >= 16 px for body/equation text at the mobile width, >= 24 px for titles [E]. SVG text scaled by `viewBox` is the common trap: use effective size from `getBoundingClientRect` height vs font-size ratio, not the attribute.
- **Contrast:** WCAG 2.2 SC 1.4.3 requires 4.5:1 for normal text, 3:1 for large text (18 pt = 24 px, or 14 pt bold = 18.5 px) [V: w3.org Understanding 1.4.3], and thresholds are not rounded (4.499 fails). For non-text objects (axes, graph strokes, slider thumbs) WCAG 1.4.11 asks for 3:1 [not re-fetched; from spec knowledge]. Compute contrast **on rendered pixels**, not CSS colors, because scenes often put text over gradients, 3D, or semi-transparent fills: sample the screenshot background around each text box (e.g. median of the ring just outside the glyph box) and take the foreground from computed color. axe-core's `color-contrast` works on DOM, and returns "incomplete" for text on images/gradients [V: axe README says it returns incomplete where it cannot be certain; JSDOM unsupported for color-contrast], so for those cases use our pixel sampler.
- **Color-only encoding:** if two series differ only by hue, simulate protanopia/deuteranopia (Machado matrices) and check the pairwise CIEDE2000 difference is above about 10 [E]. Cheap and catches a real accessibility failure.

### 2.4 Alignment, spacing, symmetry (consistency)
No standard threshold exists; these are heuristics inspired by AeSlides/SGA metrics [V for metric families, E for thresholds].
- **Alignment:** collect left/center/right x-edges (and top/middle/bottom y-edges) of sibling objects in a group; cluster within 2 px; report "near-miss" edges that differ by 1-6 px from a cluster (the visible-but-unintentional misalignment band). Flag if >20% of objects are near-misses.
- **Spacing regularity:** for objects the generator declares as a row/column/grid (`data-layout="row"`), gap standard deviation / mean < 0.1.
- **Symmetry:** only when the outline declares `symmetric: true` (e.g. a balance diagram). Mirror the bounding boxes across the declared axis; mean IoU > 0.9.
- **Visual balance:** area-weighted centroid of all non-background objects should lie within 15% of viewport center unless declared otherwise (AeSlides optimizes an imbalance metric [V]).
- **Density:** SGA targets coverage in [0.10, 0.35] of the canvas [V]. For our scenes warn outside [0.08, 0.45] [E]; max simultaneous text objects visible per step (suggest <= 7, per cognitive-load practice [E]).
- **Aspect-ratio compliance:** AeSlides treats it as a first-class metric [V]. For us: scene root must keep intended aspect or reflow; verify at each tested viewport.

### 2.5 Timeline / animation sanity
- **Frame-by-frame sampling:** drive the scene with a **virtual clock** (scene runtime exposes `seek(t)`; or Playwright's `page.clock` API if the scene uses `requestAnimationFrame`/timers [verify against the Playwright docs before adopting; not fetched]). Evaluate all geometry checks at K sample times per step: start, end, and interpolated frames. SGA uses K=11 [V]; I recommend 5 per step plus all step endpoints.
- **Policy to reconcile SGA vs OmniManim [V both]:** hard-fail overlaps at *resting* frames (step start/end); at *interpolated* frames only fail if a text object overlaps another text object for more than 25% of a transition or if an object is off-viewport and then returns without being declared an exit/enter [E]. Mid-transition overlaps otherwise warn only.
- **Timing sanity:** total scene duration <= declared budget; each step 0.3-8 s unless the step is learner-paced; no step with zero visible change (diff the frames start vs end: if perceptual diff < threshold, the step is a no-op); no flicker (more than 3 visibility toggles of one object within 500 ms); no animation faster than about 3 flashes per second (WCAG 2.3.1 flash threshold, spec knowledge not re-fetched). Honour `prefers-reduced-motion`: re-run with the media feature emulated and assert animations are disabled or non-essential.
- **Termination:** scene reaches its final state; no infinite loops/busy main thread (long task > 200 ms during steps).

### 2.6 Interaction fuzzing (Playwright)
For every control found by role (`input[type=range]`, `button`, `[role=slider]`, draggable handles, step "next/prev"):
- **Slider causality:** set to min, mid, max (and 3 random values). After each, wait for settle, then assert that the **bound output changed**: either the declared target (`data-controls="objId.prop"`) differs in geometry/attribute/pixel region, or the displayed value text changes. A slider that changes nothing = reject. Also assert monotonic response where the outline declares it (e.g. radius grows with the slider).
- **Range safety:** at min and max, re-run section 2.2 geometry checks (labels leaving the viewport at extreme values is the most common interactive failure) [E].
- **Reversibility:** set slider to a value, move away, return; screenshot hashes must match (state is a pure function of control values, no hysteresis).
- **Step-through:** click Next to the end then Previous back to the start; each state's screenshot hash must match its first visit. Check no dead ends and buttons disabled appropriately at the ends.
- **Keyboard path:** Tab through all controls; each must be reachable, show a visible focus indicator (pixel diff of focus ring > threshold), and operable with arrow keys/Enter/Space. This is accessibility and an interaction test in one.
- **Pointer/touch:** repeat essential controls via touch emulation at the mobile viewport. Target size >= 24x24 CSS px (WCAG 2.2 SC 2.5.8 Target Size Minimum, spec knowledge not re-fetched), recommend 44x44 on mobile.
- **Fuzz:** random-walk 100 actions with a seeded RNG; assert no console errors, no uncaught exceptions, and that geometry invariants (2.2) hold in every visited state. Cost is seconds.
- **Performance budget:** frame time p95 < 33 ms on a throttled CPU (Playwright CDP `Emulation.setCPUThrottlingRate` 4x) for 2D, < 50 ms for 3D [E]. Measure via `requestAnimationFrame` deltas. WebGL in headless CI may use software rendering (SwiftShader), so treat perf numbers as relative guards, not absolutes [E].

### 2.7 Accessibility
- **axe-core** on the DOM at every sampled step. Claims: finds "on average 57% of WCAG issues automatically", "returns zero false positives (bugs notwithstanding)", flags uncertain items as "incomplete" [V: axe-core README]. So: treat `violations` as hard fails; treat `incomplete` as a worklist for the pixel-based checks or human review; and **never claim accessibility from a clean axe run** (about 43% of issues need manual testing, by axe's own number).
- Canvas/WebGL content is invisible to axe. Require every scene to provide: a text alternative (`aria-label` or described-by long description), an `aria-live` region that narrates each step's state change, and labelled controls. Check they exist and change per step (compare live-region text across steps; identical text across all steps = fail).
- Playwright `page.accessibility`/ARIA snapshot to assert every control has an accessible name and role.
- Zoom/reflow: at 200% zoom and 320 px CSS width, no horizontal scroll and no loss of function (WCAG 1.4.10 reflow, spec knowledge).

### 2.8 Visual regression / perceptual diff
- Playwright `toHaveScreenshot()` uses pixelmatch with `threshold` (default 0.2) and `maxDiffPixels` [V: playwright.dev/docs/test-snapshots]. Docs warn rendering varies by OS, browser, fonts, GPU, headless mode, so **baselines must be generated in the same pinned environment (use one Docker image in CI)** [V].
- Use this only for **regression of approved scenes** (section 4) and for the verifier's own golden tests (section 6), not to decide whether a *new* scene is good. For new scenes a perceptual hash (pHash/dHash) is useful for: duplicate/near-duplicate detection and "blank or nearly blank frame" detection (variance of luminance < threshold), and "step N looks identical to step N-1" detection.
- Anti-flake: freeze animations via virtual clock, wait for fonts (`document.fonts.ready`), mask dynamic regions via `stylePath` [V].

### 2.9 Viewports
Run sections 2.2-2.7 at minimum: **1440x900 desktop, 768x1024 tablet portrait, 390x844 phone portrait, 844x390 phone landscape** [E sizes]. The mobile-multiwindow paper found text truncation up 184% in constrained windows [V], so narrow widths expose most defects. Also run at 200% device scale factor for crispness of thin strokes.

### 2.10 Math correctness (partly deterministic)
- If the scene is parameter-driven by formulas, the generator should emit a **machine-readable spec** (`scene.spec.json`: functions, parameter ranges, expected values). Verifier re-evaluates with an independent engine (SymPy/mathjs): sample the plotted function at 20 x-values and compare to rendered data (the curve points the scene stored) within tolerance 1e-6 relative. Check axis ticks match the data range, units labelled, and the equation text (MathML/LaTeX) parses and is symbolically equal to the plotted function. This is the only reliable way to verify "math correct"; an LLM reading a screenshot cannot [E].
- Invariants declared in the outline (e.g. "angles of triangle sum to 180 for all slider values") become property tests run during slider fuzzing (2.6).
- Limit: this verifies *internal consistency between spec, plot and equation*, not that the spec expresses the right concept. That is the model/human tier.

---

## 3. Model-based checks

### 3.1 When to use a VLM at all
Deterministic checks cannot see: aesthetic clutter that is not overlap, whether a diagram "looks like" what it claims, hierarchy/legibility of meaning, color-semantic mismatch, odd 3D camera framing, and pedagogic clarity. Use a VLM for these, as a **gate with narrow questions**, not a general "rate 1-10".

### 3.2 Design
- **Input:** a **filmstrip** of 6-12 frames (every step endpoint + one mid-transition) at desktop and the phone portrait viewport, with **Set-of-Mark overlays** (numbered boxes from our own DOM/scene-graph boxes) so the model can refer to objects and so we can cross-check its claims against geometry. SoM + CoT is what gave the 10% FPR / 11% FNR / 87.2% F1 widget-occlusion result [V, arXiv 2604.19081]. manimgx's numbered storyboard sheets (six frames per sheet) are the same idea [V].
- **Rubric as decomposed yes/no or enumerations with evidence**, following SlidesGen-Bench's "extract then answer" rather than a monolithic judge [V], and Code2Video's five axes as the topical backbone [V]:
  1. Element layout: list any pair of marked objects that visually collide or are hard to distinguish (must cite mark numbers).
  2. Legibility: list any text you cannot read comfortably at this size.
  3. Clutter: count distinct visual groups per frame; is there a clear focal point? (answer + one-sentence evidence).
  4. Consistency across frames: do the same objects keep the same colour/position/scale across steps unless the step says otherwise?
  5. Outline coverage: for each outline item (given as a list), answer present / absent / ambiguous and cite the frame.
  6. Semantic fit: does each label name what it points at?
- **Output** as strict JSON (schema-validated) with fields `{check_id, verdict: pass|fail|unsure, evidence_marks:[...], frame:int}`. `unsure` routes to repair or human, never silent pass.
- **Cross-validation:** a VLM `fail` that cites marks with zero geometric overlap or zero text-size problem is down-weighted but still logged (many VLM "overlap" complaints are really about closeness); a VLM `pass` never overrides a deterministic `fail`. Deterministic checks are the veto.
- **Use a different model family than the generator** [E, standard LLM-judge practice; self-preference bias is the rationale and SlidesGen-Bench lists verbosity bias and reasoning failures as judge problems [V]]. At minimum use a different model *and* a different prompt; ideally two judges from two vendors for high-stakes (T1) scenes and require agreement, with disagreement -> human.
- **Temperature 0, N=1 for repair-loop checks; N=3 majority vote for the final gate** to reduce nondeterminism [E]. SGA's criticism of VLM critics is exactly that they are stochastic [V].

### 3.3 Cost and latency (all [E]; no measured data; recalibrate on real runs)
- A 10-frame filmstrip at about 1,000 image tokens per frame + 1,500 text tokens in + 600 out is about 12k input tokens and 600 output tokens. At typical mid-tier pricing (a few dollars per million input tokens) that is on the order of **$0.02-0.10 per judge call** and 5-20 s latency. Final gate with 2 judges x 3 votes is about $0.15-0.60 and under a minute. Check current prices from the provider's pricing page before budgeting; I did not fetch them.
- AeSlides claims reflection-based visual agentic loops cost a lot at inference with limited gains [V]. So spend the VLM budget once at the end plus on repair-loop failures, not in a per-edit reflection loop.

### 3.4 Known VLM failure modes (what to design around)
- Misses small or thin overlaps (anti-aliased label touching a line) and subpixel clipping; deterministic checks own these.
- Hallucinates overlaps where objects are merely close; SoM-citation requirement and geometry cross-check mitigate.
- Cannot reliably judge math correctness from pixels (misreads subscripts, sign, small tick labels). Use 2.10 and an LLM reading the *source spec*, not the picture.
- Poor at 3D depth/occlusion judgement and camera framing from single frames; give it multiple camera angles and rely on ray-cast checks.
- Order/position bias and verbosity bias in judging [V: SlidesGen-Bench intro]; keep outputs structured and short.
- Cannot test interaction; it only sees the frames we feed it.
- Resolution limits: a 390 px phone render downsampled to model input may hide the very small text problems we want to find; run the min-font check deterministically.

### 3.5 LLM check of claims vs outline (text-only, cheap)
- Input: the **source outline** (learning objectives, ordered steps, required objects/labels) and the **extracted scene text/ARIA step narration/spec.json**. Ask a *different-family* LLM to produce: (a) per-outline-item coverage mapping to step ids, (b) any factual claim in on-screen text/narration, each tagged supported / unsupported / wrong against stated definitions and the spec, (c) any step that introduces a concept not previously introduced (prerequisite order check).
- Combine with property tests from 2.10. For anything the LLM marks `wrong`, require a second independent model to confirm before auto-rejecting; unresolved -> human.
- TeachQuiz-style end-to-end check [V: Code2Video]: generate 3-5 quiz questions from the outline (by a model that does not see the scene); have a separate model attempt them from **only** the scene's extracted step narration and the filmstrip, and compare against a no-scene baseline. A scene that does not raise the score above baseline is not teaching. Note this measures what a VLM can recover, which is a weak proxy for a human learner [E].

---

## 4. Human in the loop

### 4.1 When to require human approval
Tier by risk [E]:
- **Tier A (auto-publish after pipeline pass):** low-stakes, templated scene types the verifier has a strong track record on (e.g. a function-plot with slider using the approved component kit).
- **Tier B (sample review):** novel layouts, any VLM `unsure`, any scene that needed 3 repair iterations, or where the two judges disagreed: queue for a human glance at the filmstrip (about 30 s, desktop+phone) plus a click-through.
- **Tier C (always human):** 3D scenes until the 3D verifier has a track record, any scene teaching assessed/graded content, any math the spec checker could not independently verify, first N scenes of any new template, and any scene flagged by learners.
- Sample 10% of Tier A for audit to estimate the verifier's real false-pass rate; this is how the pipeline's trustworthiness is measured over time.

### 4.2 Approved scene library with content hash
- Key = `sha256(canonical(scene source + runtime version + asset hashes + spec.json))`. Store verdict, per-stage results, reviewer, date, pipeline version, filmstrip images, viewport set, and the model IDs used.
- Serve only scenes whose hash is in the approved table with `status=approved`; **any edit changes the hash and forces re-verification** (no silent drift). Pin runtime version into the hash so a library upgrade invalidates approvals that depend on it.
- Keep `status` in {candidate, approved, quarantined, retired}. Quarantine is instant and reversible.
- Reuse: before generating, look up an approved scene for the same (concept, template, params) to skip generation entirely.

### 4.3 Learner reporting UI
- A persistent, low-friction "Report a problem with this scene" control with 1-click reasons: overlapping/cut off, text too small, slider/button does nothing, wrong/confusing explanation, animation too fast/slow, other (free text), plus an auto-attached payload: scene hash, step index, viewport size, user agent, control values, console log tail, and optional screenshot.
- Thresholds [E]: 1 report with a "does nothing"/"cut off" reason on mobile triggers automatic re-run of the pipeline at that viewport; >= 3 distinct-learner reports or any report on Tier C auto-quarantines and opens a review item.
- Close the loop: every confirmed report becomes a **new regression test** (the scene or a minimal reproduction goes into the broken-scene suite, section 6.2) and, if the verifier missed it, a new deterministic check or rubric item. This is how the verifier improves.
- Passive signals as a weak secondary channel: rage clicks on a control, immediate exits after step 1, controls never touched; log but do not auto-act.

### 4.4 CI regression
- On every verifier or runtime change: re-run the full pipeline over (a) the golden good set, (b) the broken set, and (c) a random 20% sample of the approved library; also nightly over 100% of approved scenes against the pinned image. Visual diffs via `toHaveScreenshot` with pinned environment [V]. A diff on an approved scene blocks release until reviewed (intended change -> re-approval, new hash).
- Re-verification on dependency bumps (browser, Three.js, fonts) is the main reason approved scenes rot.

---

## 5. Proposed pipeline

Principle: cheap, deterministic, and fast stages first; each stage emits structured, line-addressable diagnostics so the repair agent can act, as in SGA's fix vectors and OmniManim's localized repair [V]. Deterministic fail is a veto.

| # | Stage | Cost/latency [E] | Auto-repair | Hard reject |
|---|---|---|---|---|
| 0 | **Contract/lint:** scene matches the runtime contract (data-roles, spec.json schema, outline-to-object map, no external URLs, bundle size limit, no `eval`) | <1 s, $0 | Add missing attributes via codemod when unambiguous | Schema invalid after repair; forbidden APIs |
| 1 | **Static spec math check** (2.10): independent evaluation of functions/invariants | 1-3 s, $0 | Fix axis range/tick labels from spec | Plotted data != spec; equation not equal to plot |
| 2 | **Load + console** (2.1) at desktop | 3-8 s, $0 | None (send error to generator) | Any console error / exception / failed request / not ready in 3 s |
| 3 | **Geometry at resting frames x 4 viewports** (2.2, 2.3 size/contrast, 2.4) | 5-20 s, $0 | Apply Minimum Separation Vector nudges, bump font size to min, wrap text, clamp into viewport; at most 1 deterministic auto-fix pass | HIGH text-text overlap, off-viewport, below min font, contrast fail not auto-fixable |
| 4 | **Timeline sampling** (2.5): interpolated frames, duration, flicker, reduced-motion | 10-30 s, $0 | Lengthen/shorten step times within bounds | No-op steps, flicker, over-budget duration, overlap policy violation |
| 5 | **Interaction fuzz** (2.6) at desktop and phone | 20-60 s, $0 | None (send failing control id and repro) | Dead slider/button, irreversibility, geometry invariant broken at extremes, keyboard unreachable, console error during fuzz |
| 6 | **axe-core + a11y contract** (2.7) at each step | 5-15 s, $0 | Add labels/live-region text from the outline | Any axe violation; live-region text identical across steps; missing alt/long description |
| 7 | **Performance guard** (2.6) | 10-20 s, $0 | Reduce particle/segment counts via declared knobs | p95 frame time over budget |
| 8 | **LLM outline/claims check** (3.5), different family | 5-20 s, $0.01-0.05 | Generator revises text/steps per missing item | Missing required outline item; `wrong` claim confirmed by second model |
| 9 | **VLM filmstrip critique with SoM** (3.2), different family | 10-40 s, $0.03-0.15 | Generator repairs per cited marks | Any `fail` with geometry-corroborated evidence; >= 2 `unsure` -> escalate |
| 10 | **Final gate:** 2 judges x N=3, TeachQuiz-style delta (optional, Tier B/C) | 30-90 s, $0.2-0.7 | None | Disagreement or low score -> human tier |
| 11 | **Human tiering and publish** (4.1); write hash to approved library | async | n/a | Reviewer reject |

**Repair loop:**
- On any `fail` in stages 0-9 the verifier returns a **structured report** (check id, object ids/lines, measured vs threshold, suggested fix, filmstrip with numbered outlines), as in manimgx's `inspect` and SGA's feedback compiler [V].
- Generator revises and the pipeline **restarts from the earliest failed stage**, but stages 3 and 9 are always re-run after any geometry-affecting edit.
- **Max 3 repair iterations** total (SGA bounds by a fixed n; AeSlides found reflection yields limited gains [V]) [E on the number]. Abort early if the failure set does not shrink between iterations (no progress) or if a previously fixed check regresses (oscillation).
- After the budget: quarantine as `needs_human`; never publish "best effort".
- Expected cost and time per scene [E]: typical pass-first-time about 1-2 min and under $0.15; with 2 repair loops about 4-6 min and under $0.60 (generator cost is extra and probably dominates).
- **Fail-closed:** any stage that crashes, times out, or returns malformed output counts as fail, not pass.

**Auto-repair vs reject policy:** auto-repair only edits that are mechanical and cannot change meaning (nudges, font bumps, clamping, adding aria text from the outline). Anything that alters content, math, step order or the explanation goes back to the generator and then through the full verifier again.

---

## 6. Testing the verifier itself

A verifier that is never tested against known-bad inputs is not evidence of anything.

### 6.1 Golden good set
- 30-50 hand-reviewed scenes covering every template/scene type (2D diagram, graph+slider, equation transform, 3D rotate/section, step timeline, mixed), including **hard-but-valid** cases: intentional overlaps (label inside box, brace over equation), dense but legible diagrams, scenes with legitimate entering-from-offscreen animation, dark and light themes.
- Metric: **false-reject rate** on golden set must be 0 for deterministic stages and <= 5% for VLM stages (VLM FPR in the literature is 10% with SoM, so expect to measure a few percent of noise and to need the SoM/geometry cross-check) [E; the literature number is V].

### 6.2 Deliberately broken set (mutation testing)
Create each fault by **programmatically mutating a golden scene**, so we know ground truth and can generate hundreds cheaply:
- Layout: shift a label onto another label (vary coverage 5%, 15%, 40% to test severity bands); push an object 1 px, 10 px, 100 px past the viewport; wrap in `overflow:hidden` clip; shrink font to 9/11/13 px; reduce contrast to 2.5/3.9/4.6:1; put text over a bright gradient region; z-order text beneath a shape; move a label to the nearest wrong object.
- Alignment: offset one item in a row by 3 px; break gap regularity; break declared symmetry.
- Timeline: remove a step's visual change; make two transitions 0.05 s; add a flicker; infinite loop.
- Interaction: disconnect the slider handler; bind slider to the wrong object; make slider extreme push a label offscreen; break Previous; remove keyboard handler; throw in the click handler.
- Accessibility: remove `aria-label`; static live region; low-contrast focus ring; 16 px tap target.
- Math: flip the sign in the plotted data vs equation; wrong axis tick values; swap curve and label.
- Missing content: delete an outline-required object; reorder steps; add an unsupported claim.
- 3D: occlude a label behind a mesh; camera inside an object; object outside camera frustum.
- Mobile-only: breakage visible only at 390 px.
- **Metrics:** per-fault-class **recall** (target >= 95% for deterministic classes, >= 80% for VLM-only classes [E]), and identification of *which* stage caught each fault (so we know which stages carry weight). Track the confusion matrix per release.
- Add a **severity ladder** for each continuous mutation (e.g. overlap 5%->40%) to measure the detection threshold, and compare it against what human raters consider a visible problem (small calibration study, 3 raters x about 100 mutants).

### 6.3 Metamorphic tests
- Invariance: re-render with a different seed, font fallback, or device scale factor; verdict must not change.
- Monotonicity: increasing mutation severity can only move verdict toward fail.
- Idempotence: running the verifier twice yields identical deterministic results; VLM stage variance across repeated runs recorded and bounded.

### 6.4 Calibrating against humans
- Have 2-3 people rate 100 sampled scenes (pass / minor / blocker). Report verifier-vs-human agreement (Cohen's kappa) and, most importantly, the **false-pass rate for human-rated blockers**. This is the real quality number. SGA and SlidesGen-Bench both validated metrics against human preference (84.4% / rho about 0.85) [V]; we should do the same on our scene distribution rather than assume their numbers transfer.
- Keep the learner-report stream as continuous ground truth.

---

## 7. What cannot be verified automatically (be honest)

- **Pedagogical effectiveness.** TeachQuiz-style proxies measure whether a VLM recovers facts [V]; they do not show a human learner understood. Only learner outcome data (Ekalavya's outcome logging) can show this.
- **Conceptual correctness of the spec.** We can verify the plot matches the equation and invariants hold (2.10) but not that the chosen equation/model correctly represents the concept; an LLM cross-check reduces but does not eliminate this. Subtle misconceptions (a "good-looking wrong" visual) pass every geometric check.
- **Aesthetics and taste.** Beauty, rhythm, "feels like 3Blue1Brown". Computational aesthetics correlate with human preference (rho about 0.85 in one study [V]) but are a proxy and correlational on slides, not interactive scenes.
- **Intent of overlaps.** Whether an overlap is a deliberate design (annotation on target) vs a bug is only decidable with explicit annotations in the contract; heuristics (SGA's) misclassify some [V: it needs 5 pattern filters].
- **Real devices.** Headless Chromium != iOS Safari/low-end Android GPUs; WebGL behaviour, font rendering, touch quirks and performance differ. Run a periodic real-device or BrowserStack pass for Tier C; the headless pipeline cannot certify it.
- **Assistive technology reality.** axe finds about 57% of WCAG issues by its own estimate [V]; screen-reader experience of a canvas/3D scene requires manual testing with real AT.
- **Cognitive load and sensory issues** (motion sickness from camera moves, photosensitivity beyond simple flash rate, colour meaning cultures, language/locale text expansion). Partial heuristics only.
- **Interactions not enumerated by roles.** Fuzzing covers discoverable controls; drag-on-canvas gestures, hover discoverability, and pinch/zoom need declared interaction metadata or they are untested.
- **Unsampled moments.** manimgx itself says "only sampled moments are checked" [V]. Time-continuous problems between samples exist; higher K trades cost for coverage.
- **Rare long-tail inputs.** Parameter combinations beyond the fuzzed set.
- Net: the pipeline gives "no known defect in tested classes at tested viewports and states, with measured recall X on our mutation suite". That is the strongest honest statement, and the learner report channel and human tiers exist because it is not "guaranteed usable".

---

## 8. Recommended build order (smallest useful first)

1. Define the **scene runtime contract** (data-roles, `data-labels`/`data-contains`, `seek(t)`, `__sceneReady`, spec.json). This is the leverage point; every check above depends on it. For 3D, mandate a Three.js scene-graph wrapper so boxes, projection and ray-casts are available.
2. Stages 0, 2, 3, 4, 5 (all deterministic) + exit-code gate + numbered-outline filmstrip output. Build the mutation suite alongside, since it defines "done" for these stages.
3. axe + a11y contract, then viewport matrix, then math spec checker.
4. VLM filmstrip stage with SoM and the decomposed rubric; calibrate FPR/recall on the mutation set and a small human-rated set before letting it veto.
5. Approved library + content hash + learner report UI + CI regression.
6. TeachQuiz-style delta only for Tier B/C, after the rest is stable.

## Sources

Verified (fetched and read, fully or in part):
- manimgx README: https://github.com/academa-labs/manimgx
- manimgx agent instructions (inspect behavior): https://manimgx.academa.ai/llms.txt
- TheoremExplainAgent (abstract page): https://arxiv.org/abs/2502.19400
- Code2Video (abstract + partial full text): https://arxiv.org/abs/2510.01174 , https://arxiv.org/pdf/2510.01174
- SGA / MVQS (ACL Findings EMNLP 2026, ~18k of 64k chars read): https://aclanthology.org/2026.findings-emnlp.454.pdf
- OmniManim "See Before You Code" (abstract): https://arxiv.org/abs/2605.15585
- AeSlides (abstract): https://arxiv.org/abs/2604.22840
- SlidesGen-Bench (abstract + intro): https://aclanthology.org/2026.emnlp-main.1482.pdf
- GUI defects multi-window VLM (abstract): https://arxiv.org/abs/2604.19081
- axe-core README: https://github.com/dequelabs/axe-core
- Playwright visual comparisons: https://playwright.dev/docs/test-snapshots
- WCAG 2.2 SC 1.4.3 Understanding: https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html

Snippet-only / unverified:
- explainx.ai ManimGX blog (claims inspect catches off-screen objects): https://explainx.ai/blog/manimgx-agent-animation-engine-rust-gpu-guide-2026
- IC3SIS 2026 "Multi-Modal Framework Combining Accessibility Metadata, OCR, and VLM Analysis" (IEEE 11608348, paywalled)
- PPTBench: https://arxiv.org/pdf/2512.02624
- WCAG 1.4.11, 2.3.1, 2.5.8, 1.4.10 numbers are from spec knowledge and were not re-fetched this session.
- Playwright `page.clock` and CDP throttling usage, Machado colour-blindness matrices, CIEDE2000 threshold: from general knowledge, check docs before implementing.
- All cost/latency/threshold figures marked [E] are estimates, not measurements.
