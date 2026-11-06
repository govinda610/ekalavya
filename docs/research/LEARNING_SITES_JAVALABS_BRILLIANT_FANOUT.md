# Java Labs, Brilliant, Fanout: Learning-Site Research and the Question-Bank Idea

Research date 2026-11-06. Extends `eklavya-ai-coding-tutor/docs/research/LEARNING_SITES_RESEARCH.md` and `FOREST_MAP_BORROWED_IMPROVEMENTS.md` (not repeated here: Brilliant's question-first/hint-ladder/leagues, fanout's topography/labs/counts, Duolingo streak data).

Evidence labels: (verified) = read on the live page this session; (inferred) = my reading; (not verifiable) = behind login or JS-rendered, could not be fetched.

---

## 0. "Java Labs": NOT identified with confidence

The user's phrase is a speech-to-text spelling. No single site matches it unambiguously. Top 3 candidates:

| # | Candidate | Evidence | Fit |
|---|---|---|---|
| 1 | **Javalab** (javalab.org, "자바실험실", by DongJoon Lee, South Korea) | Name is a near-exact phonetic match for "Java Labs". Live page (verified): "Science simulation, Probeware, Coding". Free, web-based interactive simulations (circuits, magnetic fields, Game of Life, orbit-dragging game, pulse sensing). Teacher-run **live games with QR-code join and scoreboard** (reaction-time test, element-symbol typing bubble game, orbit game). Cited by Chemical Education Xchange as a free interactive simulation repository. | Best fit if the user means "learn by manipulating things, visually". Matches the Brilliant/fanout "labs" theme. It is not a Java-language site, despite the name. |
| 2 | **LabEx Java labs** (labex.io/learn/java; github.com/labex-labs/java-practice-labs) | Verified: "Java for Beginners" path, "Completed 0 of 14 Labs", a "200+ hands-on coding challenges" track with **239 labs**, project labs ("Build Java borrowing and returning rules...", 3 labs each). Each lab opens in an in-browser guided environment; per-path completion counter. | Best fit if the user literally means Java coding practice. "Java labs" is LabEx's own phrase. Product is paid/credit-based; patterns, not content, are borrowable. |
| 3 | **CodingNomads "Java Labs project"** (codingnomads.com/introduction-to-java-101) | Search snippet: "Get Your Java Labs Project & Examples", "Clone Labs Project". Course-internal assignments repo, not a standalone learning site. | Weak. Mentioned only because the exact string appears. |

Other names the lead listed (Boot.dev, Exercism, JetBrains Academy, Codecademy, Jovian) were not found to use the "Java Labs" name. I did not investigate them further.

**Ask the user**: (a) Is it about Java the language, or a visual/simulation site (Javalab.org)? (b) Where did they see it (link, video, person)? (c) What specifically did they like: lab-style guided coding, simulations, or live classroom games? Do not build against candidate #1 or #2 until answered. The borrowable ideas below are tagged by candidate so both readings are covered.

---

## 1. Brilliant: what is new beyond the earlier note

Verified from brilliant.org/help/features/how-do-i-use-interactives-on-brilliant/ and /about/ (2026).

### Answer-input types actually in use
- **Typed expressions through an on-screen math keyboard** (digits, operators, fraction, square root, cursor arrows). The input box is outlined while editing and **turns green with a checkmark when correct**. Multi-box answers: tap to select a box.
- **Drag-and-drop answers** and **direct manipulation** (example: drag a pill-shaped handle on a stack of number tiles to add negative tiles; drag back to remove).
- **Start over** button under every problem resets the interactive to a blank state.
- Per the earlier note, plus these pages: multiple choice, numeric, sliders/graph manipulation exist; Brilliant's own help says "most problems are interactive instead of just picking a multiple-choice answer".
- **Tutor sees the learner's current entry** ("Koji can see exactly what you've entered and walk you through the next step"). This is the strongest differentiator: hint is conditioned on the learner's partial state, not canned.

### Course structure and naming (verified)
Terminology migrated: courses to **topics**, levels to **units**, lessons to **concepts**. Progress unchanged. Mission page: "we measure everything", "millions of problem tries every day" used to tune difficulty and test pedagogy. That is the calibration loop, stated by Brilliant itself.

### Authoring (partly verifiable)
- Third-party (Scholarships360, 2026-03): courses are "created by multiple developers", no single instructor, no video/lecture. Brilliant's About page says math PhDs, engineers and designers jointly "obsess" over each design question. (inferred) Content is authored by cross-functional teams as designed interactives, not exported from a bank of text questions. No public description of their internal tooling or review pipeline exists that I could find. I will not invent one.
- Daily problems and daily challenge exist (third-party reviews); details of selection logic not verifiable.

### Borrowable, ranked (value / effort for a self-hostable tutor)
1. **Hint conditioned on the learner's current partial answer** (high / low): pass the learner's draft code or answer into the hint prompt; hint must name what is wrong in *their* attempt without giving the solution. Pure prompt work.
2. **Per-problem Start over + green-on-correct input state** (medium / low): cheap affordances that remove friction in the TUI/web arena.
3. **Typed-expression answers with equivalence checking** (medium / medium): accept `1/2` = `0.5` = `2/4`. Use a CAS-like normalizer (sympy) rather than string match. Relevant for complexity-class and math questions.
4. **Direct-manipulation items** (high / high): skip for MVP; reserve for a few signature visual drills (sort, trace, memory diagrams).
5. **Rename hierarchy to topic / unit / concept** (low / low): consistent vocabulary; map to grove / clearing in the forest.

Legal: pedagogical patterns (question-first, partial-state hints, scaffold fading) are ideas and free to use. Do not copy problem text, lesson sequences, art, the Koji name, league names, or the logo. Brilliant is trademarked.

---

## 2. fanout.sh: what is new

Verified live this session: home, /labs, /blog, /pricing, /ai, sitemap. Lesson pages return only a title and one-paragraph summary to a non-JS fetch, so **in-lesson quiz and practice mechanics are (not verifiable)**.

### Facts
- **Sitemap lists 51 URLs** for the AI-engineering track alone, in a stable pattern `/ai-engineering/lessons/<slug>` plus index pages `/blogs /articles /newsletters /people /papers /communities`. So every track = lessons + curated reading lists (papers, people, communities). Slugs include `summary-pdf--...` and `...-pdf` entries: **downloadable PDF summaries as lesson types**.
- Lesson page head: title plus a one-paragraph "why it matters" abstract (example: KV cache "turning quadratic regeneration into linear appends"). Good model for a concept card's first screen.
- **Labs page** (verified): 16 labs, filter chips "All 16 / On device 14 / Live data 2". Labs named by object, not topic (Tokenizer and Context, Eval Confidence, Timeout Architect, Model Router and Pareto Explorer, PDF-to-RAG Readiness Scan). 14 of 16 run on-device (client-side), only 2 need live data.
- **Pricing page states a notable policy** (verified): the whole course catalog is covered by subscription; "model-backed AI Labs, code sandboxes, and features that call a paid third-party API" are **metered separately via credits, priced before you run them**; "No lesson or learning path requires them." Good design rule: core learning never depends on paid compute.
- **Blog is a content-expansion engine** (verified): about 100 short posts, almost all titled as a single narrow question or comparison ("Prefix cache eviction attribution window", "Label smoothing vs confidence penalty", "Consistent hash peak-to-average load ratio"), tagged by track (System design, Inference engineering, ML mathematics, AI research) with a Pro flag. Pattern: one narrow concept per page, cluster-tagged, produced weekly ("updated weekly" on course page).
- **No question bank, quiz, or spaced repetition is visible on any public page I could fetch.** Earlier note concluded no XP/streaks; nothing contradicts it. Whether lessons contain checks is unknown. Do not claim fanout has a question bank.

### On "fan-out" as a learning structure (inferred)
The name and the blog's first post ("What is fan-out? Fan-in, feeds and tail latency") refer to the systems concept: one request spawning many. The site's structure mirrors that: one map node fans out to lesson, lab, archive note, symbol page, blog explainer. For Eklavya, "fan-out" can be read as: **one concept node fans out to many question variants**. That is exactly the question-bank idea (section 4) and is a framing worth owning.

### Borrowable, ranked
1. **Concept abstract card** (high / low): every concept opens with a 1-2 sentence "what it is and why it matters" before drills.
2. **One narrow question per micro-page, tagged by track, shipped on a cadence** (high / medium): the content-expansion model; for Eklavya, one new concept or variant set per week with visible "new" marker.
3. **Reading-list indexes per pillar** (papers, people, communities) (medium / low): static markdown lists per grove.
4. **Downloadable summary per concept** (medium / low): auto-generated one-page recap (markdown/PDF) after mastery.
5. **Core free, compute metered with price-before-run** (policy, medium / low): relevant if Eklavya ever calls paid models for generation; show estimated token cost before running a generation job.
6. **Client-side labs** (high / high): 14 of 16 run on device. Aligns with self-hostable goal.

Legal: structure, naming style, and policy ideas are free to use; do not copy lesson text, lab designs wholesale, copy of the "Everything a Stripe L7 knows" tagline, or the Math Decoder symbol pages.

---

## 3. Java Labs candidates: borrowable ideas

**If Javalab.org (verified):**
- **Live classroom game with QR join and scoreboard** around a single interactive. For Eklavya: a "challenge link" where another person solves the same drill and compares times; only worth it if multi-user is ever in scope (the earlier note says probably not).
- **Teachers/learners manipulate a model and observe**: matches Seeing Theory. Lower priority than the Brilliant/fanout items.
- Each simulation page: one short explanatory paragraph plus the manipulable. Same as Seeing Theory pattern already captured.

**If LabEx (verified):**
- **Lab = small guided task with a verifiable end state**, grouped into tracks with a `Completed X of N Labs` counter and short project labs ("Build Java borrowing and returning rules... survive reopening"). Project descriptions state concrete acceptance criteria (ties go to the lowest price, integer cents, identities preserved). For Eklavya: drills should state acceptance criteria that an automated check verifies; the check result is the grade.
- Progress is a bare counter; no streaks visible without login.

---

## 4. The question-bank idea ("new questions added to the question bank")

Not a feature we can confirm in any of the three sites. This section is design guidance, grounded in the cited research where noted.

### 4.1 Question types, ordered by value-for-effort
| Type | Auto-gradable | Effort | Notes |
|---|---|---|---|
| Multiple choice (single answer, with rationale per distractor) | Yes | S | Highest throughput; distractor quality decides value |
| Predict output / predict complexity (numeric or short answer) | Yes (execute or exact match) | S | "Place your bets" pattern from earlier note |
| Fill-the-blank code | Yes (run tests) | S | Cheap and close to real work |
| Write function against hidden tests | Yes (sandbox) | M | Core arena item |
| Bug-find / spot-the-defect in snippet | Yes (line id or tests) | M | Strong transfer |
| Parsons / reorder lines | Yes (order or tests) | M | Good for novices; drag UI needed |
| Typed expression with equivalence | Yes (sympy) | M | Complexity, math |
| Explain-why (free text) | LLM-graded against rubric | M | Needs grader validation |
| Direct-manipulation interactive | Yes | L | Few, signature only |

### 4.2 Metadata per item (minimum viable schema)
`item_id` (stable, immutable), `concept_ids[]` (primary + secondary), `type`, `difficulty_prior` (1-5 from author or LLM), `difficulty_estimate` (updated from data), `prompt`, `answer_key`, `hints[]` (ordered ladder, 3-4 levels), `explanation`, `distractors[]` each with `rationale` and `misconception_id`, `variant_of` (parent item for fanned-out variants), `surface_params` (what varies), `status` (draft / validated / live / retired), `source` (human / llm + model + prompt version), `created_at`, `validated_by`, `attempt_count`, `p_correct`, `median_time`, `hint_use_rate`.

Rationale: `misconception_id` on distractors lets a wrong answer update a *specific* misconception, not just "wrong". `variant_of` supports the spaced-review need (same concept, changed surface details, as per the earlier note). Stable `item_id` is also the prerequisite flagged in `EKLAVYA_STRATEGY.md` memory (log item_id and tutor turns now).

### 4.3 Authoring pipeline (LLM-generated, then validated)
1. **Generate** from a concept spec (concept, level, misconceptions list, a few human-written exemplars) producing item JSON in the schema above.
2. **Mechanical validation** (cheap, automatic): schema valid; exactly one correct key; for code items, reference solution passes all tests and each distractor/buggy variant *fails* at least one test; for numeric items, execute to confirm the key; dedupe against the bank by embedding similarity; reading-level and length bounds.
3. **LLM-as-checker pass**: separate prompt, ideally different model, solves the item blind; flag if its answer differs from the key or if more than one option is defensible.
4. **Human spot review**: sample a fixed fraction (for example 20 percent) plus every item the checker flagged, in a simple accept/edit/reject queue. Status moves draft to validated.
5. **Shadow/live rollout**: new items enter at a low sampling weight, then rise as data accumulates.
6. **Retire** items with pathological stats (see below).

Supporting literature from this session's search (read as titles/snippets only, not full papers; verify before citing): CEUR-WS Vol-4287 paper3, "Predicting Multiple-Choice Question Difficulty and Distractor..." (Oct 2026) reports that LLM-generated incorrect submissions can match real data when evaluated by test cases and discusses CTT/IRT; Frontiers in Education 2026 "Evaluating the instrumental quality of LLM-generated..." compares LLM and human-written items; Springer (2025) shows LLM-item difficulty can be shifted by controlling linguistic features; Springer SN Comput Sci 2024 "Docimological Quality Analysis of LLM-Generated MCQs" audits items against item-writing guidelines. The consistent message: LLM items need expert/data validation, distractors are the weak point, and difficulty must be measured, not trusted.

### 4.4 Calibration from learner attempts
Log every attempt: `item_id, learner_id, correct, hints_used, time_to_answer, chosen_distractor, timestamp`.
- **Phase 1 (first dozens of attempts)**: classical statistics only. `p_correct` as difficulty; point-biserial correlation of item correctness with learner overall performance as discrimination.
- **Flag rules**: p_correct near 0 (likely mis-keyed or ambiguous), near 1 (no information), negative discrimination (stronger learners miss it more: likely wrong key), a distractor chosen by nobody (replace), a distractor chosen more than the key (inspect).
- **Phase 2 (hundreds of attempts per item)**: fit a 1PL/2PL IRT model or Elo-style rating (learner and item ratings updated per attempt) to get difficulty on a common scale. Elo is the low-effort self-hostable option; IRT libraries are heavier. A single-user local tutor will never accumulate enough data per item for stable IRT; use the author/LLM prior as the starting rating and update with Elo, and treat estimates as weak. This is an honest limit.
- Hint-use and time are part of the signal: success with 3 hints is weaker evidence than unaided success (consistent with the earlier note's mastery weighting).

### 4.5 How new questions get added over time
- **Gap-driven generation**: a nightly job finds concepts with fewer than K live items, or whose items the learner has all seen, and generates a batch for the validation queue. This is the "new questions added to the bank" behavior, made explicit and bounded.
- **Failure-driven generation**: when a learner repeatedly misses a concept via the same misconception, generate items targeting that misconception.
- **Variant fan-out**: from one validated parent, produce N variants that change surface details (names, numbers, data structure) but keep the concept; these inherit the parent's difficulty prior and are tagged `variant_of`. Mechanical check is easy: run the same hidden tests parametrised.
- **Cadence + visibility**: show "N new items this week" per grove (fanout "updated weekly" model). Never silently change an item the learner has already attempted; version instead (`item_id` stays, `revision` increments, stats reset).
- **Provenance + licensing**: record the source of each item. Do not ingest items from LeetCode, LabEx, Brilliant, etc.; generate from your own concept specs.

### 4.6 Anti-patterns to avoid
- Trusting LLM-written keys without executing them.
- Ten near-identical variants counted as ten pieces of evidence for mastery. Cap evidence per variant family.
- Letting the tutor generate the question and grade it in the same unverified call.
- Silent edits to live items.

---

## 5. Consolidated ranking (new items only, value/effort)

| Rank | Item | Source | Effort |
|---|---|---|---|
| 1 | Stable `item_id`, per-attempt logging with chosen distractor, hints, time | Brilliant (measure everything) | S |
| 2 | Hint generated from learner's current draft | Brilliant (Koji behavior) | S |
| 3 | Item schema with distractor rationale plus misconception tags | Question-bank research | S |
| 4 | Mechanical validation (execute key, distractors fail tests, dedupe) | Question-bank research | M |
| 5 | Concept abstract card on every concept | Fanout lesson pages | S |
| 6 | Variant fan-out with `variant_of` and per-family evidence cap | Fanout framing, review-surface-change idea | M |
| 7 | Gap-driven weekly generation with human accept/edit/reject queue | Fanout cadence, Brilliant authoring | M |
| 8 | Elo-style item/learner rating seeded by prior | Calibration | M |
| 9 | Acceptance-criteria-stated lab tasks with automated check | LabEx labs | M |
| 10 | Typed-expression equivalence via sympy | Brilliant math keyboard | M |
| 11 | Per-concept auto summary download; per-grove reading lists | Fanout | S |
| 12 | Price-before-run for metered generation | Fanout pricing policy | S |

---

## 6. Open questions for the user
1. Which "Java Labs"? See section 0.
2. Is the question bank for self-study only (single learner, so weak calibration) or will outcomes from other learners be collected (for example the Mittal International School testbed in the strategy notes)? This decides whether Elo/IRT is meaningful.
3. Is an accept/edit/reject human review queue acceptable as a required step, or should validated-by-execution items go live automatically?

## Sources
- https://fanout.sh/, /labs, /blog, /pricing, /ai, /ai-engineering/lessons/kv-cache, sitemap (51 URLs, first page)
- https://brilliant.org/about/, https://brilliant.org/help/features/how-do-i-use-interactives-on-brilliant/, https://scholarships360.org/college-admissions/what-is-brilliant/
- https://javalab.org/en/, https://www.chemedx.org/blog/keeping-simulations-simple-javalab
- https://labex.io/learn/java, https://github.com/labex-labs/java-practice-labs, https://codingnomads.com/introduction-to-java-101
- https://ceur-ws.org/Vol-4287/paper3.pdf, https://www.frontiersin.org/journals/education/articles/10.3389/feduc.2026.1837523/full, https://link.springer.com/chapter/10.1007/978-3-031-99261-2_14, https://link.springer.com/article/10.1007/s42979-024-02963-6 (search-result snippets only; full papers not read)
