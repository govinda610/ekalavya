# Visual explanation coverage: what the scene engine must support

Researched 2026-11-07. Read-only on source. Claim tested: "~15 building blocks".

## Verdict (short)

"~15 blocks" is about right as a count of **render primitives** (I get 14, plus 3D as an upgrade of two of them). It is wrong as a statement of what is needed, for two reasons:

1. Primitives are only half the engine. You also need ~10 **interaction primitives** (step, scrub, slider, predict-then-reveal, A/B compare, linked views, ...) and ~24 **scene templates** (compound patterns that wire primitives together). Those are where the teaching value and the effort are.
2. 14 primitives cover 92% of sampled concepts on their *primary* type, but only 87% at full fidelity (primary and secondary type both supported), and only 52% if you build just the P0 set. The shortfall is concentrated in neural-net, embedding-space, linear-algebra, attention and hardware-layout concepts, which is exactly the AI-engineering core of the curriculum.

Recommendation: ship P0 (12 types, 68% on primary type) as the first tranche, but do not stop there. P0 alone is only 52% full-fidelity. P0+P1 (17 types) is the real floor.

## Part A: classification of our own content

### Sources and method

- Curriculum: `src/eklavya/data/seed_curriculum.json` (137 concepts, 6 pillars) plus `scripts/seed_ai_curriculum.py` and `scripts/seed_supplement.py` (~170 concepts across the ML, NLP, LLM, RAG, agents, graph, MLOps, system design pillars). About 307 concepts total; memory notes say 197 nodes in the learner's live state.
- Subjects (`src/eklavya/subjects.py`): coding, maths, stats, ml, cs_theory. Answer types and axes are not visual types, so they were not used to classify.
- `src/eklavya/data/seed_questions.json`: 322 interview questions. Topic tags (ml 47, llm 40, behavioral 30, rag 29, system-design 25, statistics 23, deep-learning 20, sql 20, trees 13, dp 11, ...) were used to pull in classic DSA/SQL/behavioral concepts that the curriculum lists only as "DSA patterns".
- **165 concepts sampled** (not 60) across 15 pillar groups: Deep Learning 33, ML Theory 21, Software Eng 20 (incl. DSA/SQL), Stats/Econ 15, Vision/Speech 12, CS Fundamentals 11, RAG 10, MLOps 7, GenAI Eng 7, Agents 7, Startup 6, Research 6, Graph ML 6, System Design 3, Behavioral 1.
- Each concept got ONE primary and at most one secondary visual type. The classification is my own judgment (single rater, no learner data), so treat percentages as +/- 5 points. The full per-concept list is in the appendix.

### Tally (primary type, n = 165)

| Rank | Type | n | % | Cum % |
|---|---|---|---|---|
| 1 | ARCH: system architecture / data-flow boxes and arrows | 19 | 12 | 12 |
| 2 | FPLOT: function plot with parameter sliders | 15 | 9 | 21 |
| 3 | GRAPH: graph / network traversal, message passing | 12 | 7 | 28 |
| 4 | SEQ: sequence / timeline diagram between actors | 11 | 7 | 35 |
| 5 | DSA: data-structure / algorithm state animation | 11 | 7 | 41 |
| 6 | EMBED: point cloud / embedding space | 11 | 7 | 48 |
| 7 | DIST: probability distribution / sampling | 11 | 7 | 55 |
| 8 | NNFLOW: layered network, tensor-shape forward/backward flow | 11 | 7 | 61 |
| 9 | CMP: comparison matrix / taxonomy / lineage | 9 | 5 | 67 |
| 10 | NONVIS: no useful visual (narrative, practice) | 9 | 5 | 72 |
| 11 | HW: memory / hardware layout (stack, heap, pages, GPU) | 7 | 4 | 76 |
| 12 | STEP: code / memory step-through trace | 7 | 4 | 81 |
| 13 | LINALG: vector / matrix transformation | 6 | 4 | 84 |
| 14 | TSER: time-series chart | 6 | 4 | 88 |
| 15 | ATTN: token strip / attention heatmap | 5 | 3 | 91 |
| 16 | TABLE: table / dataframe transform | 4 | 2 | 93 |
| 17 | METRIC: metric curves, funnels, cohorts | 4 | 2 | 96 |
| 18 | FSM: state machine / automaton | 3 | 2 | 98 |
| 19 | LAND: loss surface / optimizer path | 3 | 2 | 99 |
| 20 | DERIV: equation derivation / geometric proof | 1 | 1 | 100 |

Observations:
- **No single dominant type.** The top type is 12%. Top 8 types are needed to reach 61%. This is a long, flat distribution, which is itself the argument against a tiny block set.
- STEP is only 4% as a primary type, but it is the **most common secondary** (21 concepts). Stepping is an interaction wrapper over other primitives, not a primitive. Same for SEQ, TABLE, CMP as secondaries.
- ARCH is the biggest bucket. It is also the cheapest (boxes and arrows). Do not let its size distract from the harder, higher-value ones (NNFLOW, EMBED, ATTN).
- DERIV and LAND are small as *primary* types, but derivation shows up as a secondary 7 times (DPO, backprop, KKT, MLE, Black-Scholes). It is a thin layer on KaTeX.
- 3D surface is rare (3 concepts). A 2D contour plot with a draggable point and a gradient arrow teaches the same thing for most of them.

### Long tail (concepts the P0+P1 set teaches poorly)

Ranked by how much they matter for the target roles:

| Concept | Why it escapes | What to do instead |
|---|---|---|
| Diffusion forward/reverse process | Needs image-space noise animation, not a chart | Pre-rendered Manim clip, or a small canvas denoising demo (1 template, later) |
| GPU warps / occupancy / coalescing | Needs a per-thread lane view | HW template variant: lane grid with colored memory transactions. Worth building: GPU/inference is a flagship pillar |
| Object detection NMS / IoU | Bounding boxes on an image | Canvas template: draggable boxes with live IoU. Small, doable |
| Image segmentation types, OCR/layout | Needs real images | Use static image with overlay layers (toggle), no engine work |
| Speech: mel spectrogram, CTC alignment | Spectrogram heatmap plus alignment lattice | HEATMAP grid for the spectrogram; CTC lattice as a graph. Fits existing primitives |
| Mech interp: superposition, SAE | Geometry in high dimension | Projected 2D/3D scatter with toggles; the toy-model plot is a known 2D picture |
| Measure theory, Turing machines, P vs NP | Abstract; the "picture" is a proof or a set diagram | Equation/derivation morph plus a Venn/set diagram; accept weaker visual |
| Tool-call retries, idempotency, injection | Behavioral sequences | SEQ template with fault injection (drop a message, retry). Covered |
| Rust-style ownership, C UB | Needs real memory model with addresses | STEP with a memory pane; can reuse a Python-Tutor-like trace format |
| Startup, legal, psychology, behavioral | No spatial structure | Do NOT force a visual. Use cards, checklists, worked examples, flip cards. These are the 5% NONVIS |
| Anything novel the tutor invents on the fly | No template | Escape hatch: the repo already supports sandboxed `html`/`viz` artifacts (`src/eklavya/artifacts.py` KINDS). Keep it as the long-tail fallback, and Manim video (see `MANIM_VIDEO_INTEGRATION.md`) for 3b1b-style one-offs |

## Part B: evidence from outside systems

Verified directly this session (fetched pages): Python Tutor, VisuAlgo, Seeing Theory, bbycroft LLM visualization, Tangle, Manim docs. Verified from earlier repo notes: Brilliant (`LEARNING_SITES_JAVALABS_BRILLIANT_FANOUT.md`). The rest (3Blue1Brown video techniques, Setosa, Immersive Linear Algebra, TensorFlow Playground, Transformer Explainer, Distill) is from my background knowledge and was NOT re-verified here. Treat those rows as informed but unconfirmed.

| Source | What it does (technique) | Status |
|---|---|---|
| Python Tutor | Step-by-step visualization of variables, objects, pointers and stack frames; used by 25M+ people | Verified (page) |
| VisuAlgo | Data structure and algorithm animation; self-paced stepping | Verified (page) |
| Seeing Theory | D3 interactive probability and statistics visualizations | Verified (page) |
| bbycroft LLM viz | 3D animated nano-gpt (85k params) with a guided walkthrough; models up to GPT-3 size | Verified (page) |
| Tangle | Reactive documents: draggable numbers in prose that update dependent text and charts | Verified (page) |
| Manim / 3b1b | Programmatic animation; equation morphing via `TransformMatchingTex` | Verified (docs); wider 3b1b technique list is background knowledge |
| 3Blue1Brown, recurring | Transformed-grid linear transformations, equation morphs, geometric proofs, a continuous quantity swept by a moving point, "show the discrete then the limit", zoom to scale | Background (unverified here) |
| Brilliant | Predict-then-answer, drag/drop, direct manipulation of shapes and graphs, sliders; "most problems are interactive instead of multiple choice" | Verified via repo notes |
| Setosa (Explained Visually) | Scroll-driven stories; PCA/Markov/eigenvectors with a draggable parameter | Background |
| Immersive Linear Algebra | Drag basis vectors, see determinant / span live | Background |
| TensorFlow Playground | Build-your-own small network; toggle features, watch decision boundary and loss curve | Background |
| Transformer Explainer | Linked views: tokens, attention, temperature slider in one page | Background |
| Distill / explorable explanations | Linked brushing, scrubbable text numbers, small-multiples | Background |

### Interaction primitives (the second half of the engine)

| # | Interaction | Examples |
|---|---|---|
| 1 | **Step** (next/prev/play, with breakpoint) | Python Tutor, VisuAlgo |
| 2 | **Scrub** (timeline slider over a trace or animation) | Manim players, Transformer Explainer |
| 3 | **Parameter slider** (one or two live parameters) | Seeing Theory, Playground |
| 4 | **Drag object** (point, vector, boundary, bar) | Immersive Linear Algebra, Brilliant |
| 5 | **Predict-then-reveal** (commit a guess first) | Brilliant; we already have a "place your bets" pattern in repo notes |
| 6 | **Compare A/B** (two settings or two algorithms side by side) | TF Playground, bias-variance |
| 7 | **Linked views** (hover in one highlights in another) | Transformer Explainer, Distill |
| 8 | **Zoom / drill** (collapse-expand a block to its internals) | bbycroft |
| 9 | **Camera orbit** (3D only) | bbycroft |
| 10 | **Build / edit** (add a layer, edit input, change code) | TF Playground, Python Tutor |
| + | **Inject fault** (drop a message, flip a bit, bad input) | Fits SEQ, distributed systems; not seen elsewhere, derived from our content |

## Part C: conclusion

### Render primitives (14)

| ID | Primitive | Covers types | Tier |
|---|---|---|---|
| R1 | Plot2D (curves, scatter, bars, histogram, bands) | FPLOT, DIST, TSER, METRIC | P0 |
| R2 | Node-link diagram (nodes, edges, labels, highlight, auto-layout) | GRAPH, FSM, ARCH, TREE | P0 |
| R3 | Lane/sequence diagram (actors, timed messages) | SEQ | P0 |
| R4 | Cell grid (array, DP table, DataFrame, matrix, heatmap) | DSA, TABLE, ATTN, LINALG numbers | P0 |
| R5 | Tree layout | DSA (trees, B-tree, heap, AST) | P0 |
| R6 | Code view with line highlight and variable pane | STEP | P0 |
| R7 | Comparison table / taxonomy cards | CMP | P0 |
| R8 | KaTeX equation with step highlight and morph | DERIV | P0 (thin) |
| R9 | Token strip (colored spans, per-token values) | ATTN, tokenization | P1 |
| R10 | Layered network / tensor-block diagram with shapes | NNFLOW | P1 |
| R11 | 2D vector canvas (grid, basis vectors, transform) | LINALG, EMBED, boundaries | P1 |
| R12 | Memory/hardware box layout (address cells, hierarchy) | HW | P1 |
| R13 | Contour plot with draggable point and gradient path | LAND | P2 |
| R14 | 3D scene (surface, orbit) | LAND 3D, bbycroft-style | P2 |

R1-R8 are mostly standard libraries (a chart lib, a graph layout lib, KaTeX) wired to a common scene-state format. R10, R11, R12 need custom drawing.

### Priority tiers (primary-type coverage, n = 165)

| Tier | Adds | Cumulative coverage (primary type) | Full fidelity (primary + secondary supported) |
|---|---|---|---|
| P0 | R1-R8: STEP, DSA, FPLOT, DIST, TSER, METRIC, GRAPH, FSM, ARCH, SEQ, CMP, TABLE (12 types) | 68% (112/165) | 52% (85/165) |
| P1 | R9-R12: NNFLOW, EMBED, LINALG, ATTN, HW | 92% (152/165) | 87% (144/165) |
| P2 | R13-R14: LAND, DERIV (3D/contour) | 95% (156/165) | 95% (156/165) |
| Not covered | NONVIS | 5% (9/165) | n/a, use cards/worked examples |

Why P0 is weak at full fidelity: 27 of its 112 concepts have a P1 type as their secondary (an architecture that also needs a tensor-shape view, a graph that also needs an embedding view). The first tranche should therefore include at least R10 (NNFLOW) and R9 (token strip) early, because the AI pillars (Deep Learning 33, RAG 10, GenAI 7, Agents 7) are the learner's flagship target.

### Concept type to primitive to interaction

| Concept type | Primitive(s) | Interaction | Example concepts |
|---|---|---|---|
| Code / memory trace | R6 + R12 | step, scrub, predict next line, build (edit code) | Python data model, C pointers, closures |
| DS/algorithm | R4/R5/R2 + R6 | step, predict, compare A/B, drag input | Two Sum, DP, B-tree, Dijkstra |
| Function and parameter | R1 | slider, drag, compare A/B | Sigmoid, regularization, MLE, scaling laws |
| Distribution / sampling | R1 | slider, drag, repeat-sample button | CI, Bayes, MCMC, A/B power |
| Vector / matrix | R11 + R4 | drag basis, scrub transform | SVD, LoRA, RoPE, cosine vs dot |
| Loss landscape | R13 (R14) | drag point, step optimizer, compare optimizers | GD, Adam, momentum |
| Network forward/backward | R10 + R4 | step, zoom/drill, hover link, build | Backprop, CNN, LSTM, MoE |
| Attention / tokens | R9 + R4 | hover link, slider (temperature), predict next token | QKV, BPE, top-p, chunking |
| Graph / message passing | R2 + R4 | step, drag node, predict | GNN, PageRank, HNSW, causal DAG |
| Sequence / protocol | R3 | step, inject fault, predict | TLS, Raft, MCP, ReAct, continuous batching |
| State machine | R2 | step, input string, predict | Automata, LangGraph, constrained decoding |
| Table / SQL | R4 | step (row by row), predict result | Joins, window functions, RRF |
| Embedding space | R11 + R1 | drag query, slider k, linked view | kNN, PCA, k-means, CLIP |
| Time series | R1 | scrub, slider, compare A/B | ARIMA, GARCH, STFT |
| Architecture / data flow | R2 (+R3) | zoom/drill, step request, inject fault | RAG, ML pipeline, multi-tenant, K8s |
| Hardware / memory | R12 | step, zoom | Virtual memory, KV cache, GPU hierarchy |
| Metrics | R1 + R4 | slider (threshold), linked views | ROC/PR, recall@k, LTV/CAC |
| Derivation / proof | R8 (+R11 for geometric) | step, reveal, predict next line | DPO, KKT, Bellman, ELBO |
| Taxonomy / comparison | R7 | compare A/B, filter | Optimizers, BERT variants, RL algorithms |
| No spatial structure | cards | predict-then-reveal, flip card | Startup, legal, behavioral |

### Scene templates (compound patterns, ~24)

P0 (11): `code-trace`, `array-algo-stepper`, `tree-ops`, `graph-traversal`, `dp-table-fill`, `function-explorer` (1-2 sliders), `distribution-explorer`, `sequence-protocol` (with fault injection), `state-machine-runner`, `architecture-walkthrough` (zoomable boxes, request animation), `sql-table-transform`.
P1 (9): `forward-pass-tensor-shapes`, `backprop-step`, `attention-heatmap`, `tokenizer-playground`, `embedding-space-query`, `matrix-transform-2d`, `memory-layout` (stack/heap/page/KV cache), `kv-cache-batching-timeline`, `metric-threshold-explorer` (ROC/PR).
P2 (4): `loss-landscape-descent`, `derivation-stepper`, `time-series-decompose`, `compare-two-algorithms` (A/B race).

### What would NOT be covered, and what to do

- ~5% with no spatial structure (startup, legal, behavioral, safety discussion): do not force visuals; use cards, checklists, worked examples, predict-then-reveal text.
- ~10% of concepts need fidelity beyond P0+P1 (diffusion, speech lattices, image-space CV, high-dimensional geometry): handle with a pre-rendered Manim clip, a static image with overlay toggles, or a bespoke sandboxed html/viz artifact. Do not build a template for each one until usage shows demand.
- Anything the tutor invents mid-lesson: keep the existing sandboxed html/viz artifact path as the explicit escape hatch.

### Caveats

- Single rater, my taxonomy of 20 types. A learner study or a second rater would sharpen the percentages, and a different split (e.g. folding TABLE into DSA) moves them by a few points.
- The sample over-represents AI/ML (Deep Learning + ML Theory + RAG + GenAI + Agents are about 45% of sampled concepts) because the curriculum itself does. If the school/maths/economics subjects grow, FPLOT, DIST, DERIV and geometric proof will rise, and R8 (equation morph) will need to be thicker than "thin".
- Part B rows marked Background were not re-verified this session.

## Appendix: full classification (165 concepts)

Format: pillar | concept | primary | secondary. Type codes are defined in the tally table.

- CS Fundamentals | Computer architecture: NAND, ALU, CPU | HW | FSM
- CS Fundamentals | OS internals: processes, scheduling, virtual memory | HW | SEQ
- CS Fundamentals | Networks: TCP/IP, TLS, DNS handshakes | SEQ | ARCH
- CS Fundamentals | C systems programming: pointers, malloc, UB | STEP | HW
- CS Fundamentals | Database internals: B-trees, LSM, MVCC, WAL | DSA | SEQ
- CS Fundamentals | Compilers: lexing, parsing, AST, bytecode VM | DSA | STEP
- CS Fundamentals | Distributed systems: Raft, replication, CAP | SEQ | FSM
- CS Fundamentals | Theory of computation: automata, Turing machines | FSM | CMP
- CS Fundamentals | JS event loop, closures, async/await | STEP | SEQ
- CS Fundamentals | TypeScript type system, generics | CMP | STEP
- CS Fundamentals | Frontend: DOM, React hooks, routing | ARCH | STEP
- Software Eng | Python data model: mutability, identity, references | STEP | HW
- Software Eng | Python OOP: dunder methods, MRO | DSA | STEP
- Software Eng | Python concurrency: GIL, threads, asyncio | SEQ | STEP
- Software Eng | Generators, decorators, closures, context managers | STEP | SEQ
- Software Eng | pytest/Hypothesis/mypy testing | NONVIS | STEP
- Software Eng | DSA patterns: arrays, trees, graphs, DP | DSA | STEP
- Software Eng | LeetCode practice cadence | NONVIS | -
- Software Eng | Git advanced: rebase, cherry-pick, bisect | GRAPH | STEP
- Software Eng | API design: REST, GraphQL N+1, gRPC | SEQ | ARCH
- Software Eng | System design: load balancing, caching, queues | ARCH | SEQ
- Software Eng | Two Sum / hash map (seed question) | DSA | STEP
- Software Eng | Valid parentheses / stack | DSA | STEP
- Software Eng | Binary search | DSA | FPLOT
- Software Eng | Dynamic programming (knapsack, LIS) | DSA | TABLE
- Software Eng | Heap / priority queue | DSA | -
- Software Eng | Linked list reversal | DSA | STEP
- Software Eng | Bit manipulation | STEP | TABLE
- Software Eng | SQL joins and window functions | TABLE | -
- Software Eng | Graph BFS/DFS/Dijkstra | GRAPH | DSA
- Software Eng | Big-O complexity growth | FPLOT | -
- ML Theory | Linear algebra: vectors, dot products, norms | LINALG | -
- ML Theory | Eigen, SVD, change of basis | LINALG | -
- ML Theory | Calculus: gradients, chain rule, Jacobians | FPLOT | LAND
- ML Theory | Gradient descent, learning rate, SGD variants | LAND | FPLOT
- ML Theory | Convex optimization, KKT, duality | LAND | DERIV
- ML Theory | Linear regression and least squares | FPLOT | LINALG
- ML Theory | Regularization ridge/lasso, bias-variance | FPLOT | LAND
- ML Theory | Logistic regression, sigmoid, decision boundary | FPLOT | EMBED
- ML Theory | Cross-validation and data leakage | CMP | TABLE
- ML Theory | ROC-AUC, precision-recall tradeoff | METRIC | DIST
- ML Theory | k-NN and distance metrics | EMBED | -
- ML Theory | SVM and kernel trick | EMBED | LINALG
- ML Theory | Decision trees and splitting criteria | DSA | EMBED
- ML Theory | Bagging, random forest, boosting | CMP | EMBED
- ML Theory | k-means / DBSCAN clustering | EMBED | STEP
- ML Theory | PCA | EMBED | LINALG
- ML Theory | t-SNE / UMAP | EMBED | -
- ML Theory | Information theory: entropy, KL | DIST | DERIV
- ML Theory | Measure theory, sigma-algebras | DERIV | CMP
- ML Theory | Numerical methods: floating point, LU/QR | HW | DERIV
- ML Theory | Fourier transform, convolution theorem | FPLOT | TSER
- Stats/Econ | Probability: distributions, expectation, Bayes rule | DIST | -
- Stats/Econ | Confidence intervals, hypothesis testing, p-values | DIST | -
- Stats/Econ | Maximum likelihood estimation | FPLOT | DIST
- Stats/Econ | Bayesian inference: prior to posterior, conjugacy | DIST | -
- Stats/Econ | MCMC: Metropolis-Hastings, HMC | DIST | STEP
- Stats/Econ | Monte Carlo and importance sampling | DIST | -
- Stats/Econ | Causal inference: DAGs, confounding, do-calculus | GRAPH | -
- Stats/Econ | Difference-in-differences / RDD / IV | FPLOT | GRAPH
- Stats/Econ | Panel data fixed effects | TABLE | FPLOT
- Stats/Econ | A/B testing, power, CUPED, sequential tests | DIST | METRIC
- Stats/Econ | Portfolio theory, efficient frontier | FPLOT | -
- Stats/Econ | Brownian motion, Ito, Black-Scholes | TSER | DERIV
- Stats/Econ | GARCH volatility clustering | TSER | -
- Stats/Econ | ARIMA, stationarity, autocorrelation | TSER | -
- Stats/Econ | Forecast backtesting rolling windows | TSER | -
- Deep Learning | Neural nets and backprop | NNFLOW | DERIV
- Deep Learning | Activation functions | FPLOT | -
- Deep Learning | Loss functions: MSE vs cross-entropy | FPLOT | -
- Deep Learning | Optimizers: momentum, Adam | LAND | -
- Deep Learning | Dropout, weight decay, early stopping | METRIC | NNFLOW
- Deep Learning | BatchNorm / LayerNorm / RMSNorm | NNFLOW | DIST
- Deep Learning | PyTorch autograd and computation graph | GRAPH | STEP
- Deep Learning | PyTorch training loop | STEP | NNFLOW
- Deep Learning | CNN: filters, pooling, receptive field | NNFLOW | LINALG
- Deep Learning | RNN / LSTM gates, vanishing gradients | NNFLOW | STEP
- Deep Learning | Weight initialization (Xavier/He) | DIST | NNFLOW
- Deep Learning | Embedding layers, word2vec analogy | EMBED | -
- Deep Learning | Self-attention QKV, scaled dot-product | ATTN | LINALG
- Deep Learning | Multi-head attention, full Transformer block | NNFLOW | ATTN
- Deep Learning | Positional encoding, RoPE | LINALG | FPLOT
- Deep Learning | Causal vs bidirectional masking | ATTN | -
- Deep Learning | MQA/GQA/FlashAttention | HW | ATTN
- Deep Learning | BPE / WordPiece tokenization | ATTN | STEP
- Deep Learning | Decoding: temperature, top-k, top-p, beam | DIST | ATTN
- Deep Learning | Scaling laws, Chinchilla | FPLOT | -
- Deep Learning | Mixture of experts routing | NNFLOW | ARCH
- Deep Learning | Mamba / SSM | NNFLOW | STEP
- Deep Learning | RL: MDP, Bellman, Q-learning | GRAPH | STEP
- Deep Learning | Policy gradients, PPO, GRPO | CMP | DERIV
- Deep Learning | RLHF pipeline, DPO derivation | ARCH | DERIV
- Deep Learning | LoRA low-rank adapters | LINALG | NNFLOW
- Deep Learning | Quantization INT8/4, GPTQ/AWQ | FPLOT | HW
- Deep Learning | Diffusion forward/reverse process | DIST | NNFLOW
- Deep Learning | VAEs, GANs, flows | CMP | NNFLOW
- Deep Learning | CLIP contrastive embedding | EMBED | NNFLOW
- Deep Learning | ViT patch tokenization | NNFLOW | ATTN
- Deep Learning | GPU memory hierarchy, CUDA coalescing, warps | HW | STEP
- Deep Learning | Distributed training: FSDP, ZeRO, TP/PP | HW | ARCH
- GenAI Eng | KV cache and PagedAttention | HW | SEQ
- GenAI Eng | Continuous batching | SEQ | HW
- GenAI Eng | Speculative decoding | SEQ | ATTN
- GenAI Eng | Structured / constrained decoding | FSM | ATTN
- GenAI Eng | LLM serving: TTFT, TPOT, SLOs | SEQ | METRIC
- GenAI Eng | Prompt engineering: few-shot, CoT | NONVIS | CMP
- GenAI Eng | LLM evaluation, LLM-as-judge | CMP | METRIC
- RAG | Embedding cosine vs dot product | LINALG | EMBED
- RAG | Chunking and overlap | ATTN | -
- RAG | HNSW / IVF / PQ index internals | GRAPH | EMBED
- RAG | Baseline RAG pipeline | ARCH | SEQ
- RAG | Hybrid retrieval, Reciprocal Rank Fusion | TABLE | METRIC
- RAG | Cross-encoder reranking, MMR | CMP | EMBED
- RAG | HyDE / parent-document retrieval | ARCH | -
- RAG | RAG evaluation recall@k, MRR, nDCG | METRIC | TABLE
- RAG | Graph RAG | GRAPH | ARCH
- RAG | Multi-tenant isolation, RLS | ARCH | -
- Agents | ReAct loop | SEQ | FSM
- Agents | Tool calling, retries, idempotency | SEQ | -
- Agents | Agent memory types | ARCH | CMP
- Agents | LangGraph state graphs, checkpointing | FSM | GRAPH
- Agents | Multi-agent supervisor/choreography | ARCH | SEQ
- Agents | MCP JSON-RPC, transports | SEQ | ARCH
- Agents | Prompt injection and guardrails | SEQ | ARCH
- Graph ML | Graph theory basics, adjacency formats | GRAPH | TABLE
- Graph ML | PageRank, centrality, communities | GRAPH | LINALG
- Graph ML | Spectral graph theory, Laplacian | LINALG | GRAPH
- Graph ML | Knowledge graphs, RDF, Cypher | GRAPH | TABLE
- Graph ML | GNN message passing, GCN, GAT | GRAPH | NNFLOW
- Graph ML | TransE KG embeddings | EMBED | -
- MLOps | MLflow experiment tracking | NONVIS | TABLE
- MLOps | Docker / Kubernetes basics | ARCH | -
- MLOps | CI/CD for ML | ARCH | -
- MLOps | Drift detection | DIST | TSER
- MLOps | Airflow DAGs | GRAPH | -
- MLOps | Spark narrow vs wide, shuffle | ARCH | TABLE
- MLOps | Shadow and canary deployment | ARCH | SEQ
- System Design | ML pipelines end to end | ARCH | -
- System Design | Designing production RAG / agent / multi-tenant | ARCH | -
- System Design | Real-time inference autoscaling | ARCH | METRIC
- Vision/Speech | Object detection, anchors, NMS, mAP | EMBED | STEP
- Vision/Speech | YOLO grid prediction | NNFLOW | EMBED
- Vision/Speech | Image segmentation types | CMP | -
- Vision/Speech | FAISS index types | EMBED | GRAPH
- Vision/Speech | OCR / layout / IDP pipelines | ARCH | -
- Vision/Speech | STFT, mel spectrogram, MFCC | TSER | FPLOT
- Vision/Speech | CTC alignment, blank token | STEP | TABLE
- Vision/Speech | RNN-T vs CTC vs AED | CMP | SEQ
- Vision/Speech | Speaker diarization pipeline | ARCH | EMBED
- Vision/Speech | Indic tokenization fertility | ATTN | -
- Vision/Speech | WER vs CER | TABLE | STEP
- Vision/Speech | SpecAugment | TSER | -
- Research | Mech interp: superposition, SAEs, circuits | EMBED | NNFLOW
- Research | Activation patching | NNFLOW | -
- Research | JEPA / world models | ARCH | -
- Research | AI safety: reward hacking, constitutional AI | NONVIS | CMP
- Research | Looped transformers | NNFLOW | -
- Research | Reasoning models, test-time compute | FPLOT | -
- Startup | Unit economics: LTV/CAC, churn, cohort retention | METRIC | FPLOT
- Startup | Pricing and business models | FPLOT | CMP
- Startup | Growth loops, funnels | ARCH | METRIC
- Startup | Positioning / Mom Test / founder sales | NONVIS | -
- Startup | Legal/finance/incorporation for founders | NONVIS | CMP
- Startup | Founder psychology | NONVIS | -
- Behavioral | Behavioral interview (STAR) | NONVIS | -
