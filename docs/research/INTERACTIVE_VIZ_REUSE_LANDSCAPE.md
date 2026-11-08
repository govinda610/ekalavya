# Interactive 3B1B-style explanations: reuse vs build (landscape as of 2026-11-07)

Method. **[V]** = verified live: GitHub REST API (stars/licence/last push, fetched 2026-11-07) and/or the repo README / vendor page fetched this session. **[S]** = seen only in a search snippet or secondary source; treat as unverified. Nothing was installed or run; "works well" claims are NOT tested.

## 1. Comparison table

| Candidate | Licence | Stars / last push | Browser-ready | 2D / 3D | Live params (sliders/drag) | Scrub / step timeline | Math typesetting | mp4 export | LLM-friendly |
|---|---|---|---|---|---|---|---|---|---|
| **manim-web** (maloyan) | MIT [V] | 511 / 2026-11-04 [V] | Yes, CDN ESM + npm; React/Vue/web-component [V] | Both (three.js; orbit controls) [V] | Draggable/Hoverable/Clickable mobjects [V]; no slider-to-scene-rebuild story seen | Built-in player: play/pause/scrub/segment nav [V] | KaTeX (subset of LaTeX); Typst via opt-in WASM [V] | GIF, MP4/WebM via WebCodecs, in-browser [V] | Manim API (LLMs know it); `py2ts` converter; `onLog` for agent debug loops [V]. Young, single maintainer, ported largely by coding agents (own claim) |
| **ManimGX** (academa-labs) | Code MIT; native wheels GPL-3.0+ (bundles x264) [V] | 2573 / 2026-11-02 [V] | Yes, via npm: Pyodide in a Web Worker + WebGPU [V] | Both, strong 3D (PBR) [V] | Not documented as interactive; it is a renderer | Not seen; `manimgx inspect` is for agent QA | Typst/mitex, no LaTeX install [V] | Yes, fast native H.264 [V] | Explicitly agent-targeted: llms.txt, Manim CE API [V]. WebGPU-only in browser (support caveat), Pyodide load weight |
| **Lumen** (Dhanesh-Pottekula) | **None declared** [V] | 0 / 2026-10-03 [V] | Canvas player (React/Vite) [V] | 2D canvas | Not described | Deterministic, seekable `render(ctx,t)` [V] | "LaTeX-style math" [V] | No (by design) [V] | LLM emits JSON storyboard of beats [V]. Closest to the desired spec idea, but zero adoption and no licence: **reference design only, do not depend on** |
| **Motion Canvas** | MIT [V] | 19.7k / 2026-07-02 [V] | Editor + player in browser (Vite) | 2D only | Editor-time, not learner-facing | Timeline editor; generator-based scenes | LaTeX via MathJax | Yes (render plugin) | TS code, deterministic. Last push 4 months ago [V] |
| **Remotion** | Source-available, not OSI (`NOASSERTION`) [V]; free up to 3 people, otherwise company licence; "Automators" tier $0.01/render, $100/mo min for prompt-to-video apps and embedding the Player [V, pricing page] | 71k / 2026-11-06 [V] | Yes (Player is embeddable React) | Both (React + three via R3F) | Yes (React props) | Timeline/Player | Bring your own | Yes | **Licence-unsafe for a SaaS** product (see section 2) |
| **Theatre.js** | Apache-2.0 [V] | 12.9k / **2024-08-14** [V] | Yes | 3D-focused (R3F) | Studio is an authoring UI | Sequence timeline | none | no | Effectively dormant for 2+ years [V]; author-time tool, wrong fit |
| **GSAP** | Free incl. commercial after Webflow acquisition, but proprietary "standard licence", not OSI [S: gsap-skills README snippet; GitHub API gave no SPDX] | 30k / 2026-11-04 [V] | Yes | DOM/SVG/canvas | Yes | Timeline with scrub/seek (well-known) | none | none | Generic UI tweening; read the licence text before shipping |
| **Mafs** | MIT [V] | 3.4k / 2026-11-05 [V] | React components only | 2D only | **Best-in-class**: `useMovablePoint`, sliders, function plots [description + known API] | None built in (you add time state) | KaTeX-style via your own | none | Declarative JSX, LLM-friendly; React build step needed |
| **JSXGraph** | LGPL-3.0 [V] | 1.5k / 2026-11-06 [V] | Yes, vanilla JS | 2D (limited 3D) | Sliders, draggable geometry | none | MathJax/KaTeX | none (SVG/PNG) | Good geometry; LGPL is workable if loaded as an unmodified separate file, get legal review |
| **MathBox** | MIT [V] | 1.5k / **2023-05** [V] | Yes (three.js) | 3D math | Yes | none | none native | none | Unmaintained since 2023 |
| **three.js** | MIT [V] | 117.7k / 2026-11-06 [V] | Yes | 3D | Anything you build | None (use own) | n/a | `MediaRecorder` / WebCodecs | Foundation; healthy |
| **react-three-fiber** | MIT [V] | 33.5k / 2026-10-21 [V] | React | 3D | via React state | none | n/a | none | Needs React |
| **Babylon.js** | Apache-2.0 [V] | 26.3k / 2026-11-06 [V] | Yes | 3D | Yes | animation groups | n/a | n/a | Heavier than three.js for this use |
| **KaTeX** | MIT [V] | 20.5k / 2026-11-05 [V] | Yes | n/a | n/a | n/a | Fast, LaTeX subset | n/a | Use it |
| **MathJax** | Apache-2.0 [V] | 2.4k / 2026-11-05 [V] | Yes | n/a | n/a | n/a | Fuller LaTeX, slower | n/a | Fallback when KaTeX lacks a macro |
| **Typst (wasm)** | Apache-2.0 [V] | 57k / 2026-11-06 [V] | Via WASM (manim-web opt-in [V]) | n/a | n/a | n/a | Modern syntax | n/a | LLMs know LaTeX better |
| **marimo** + **anywidget** | Apache-2.0 / MIT [V] | 23.5k and 0.9k, both pushed 2026-11-06 [V] | Python notebook, WASM export | via widgets | Reactive sliders are native | cell-level only | LaTeX | none | Authoring env for a Python notebook, not an embeddable learner player |
| **Penrose** | MIT [V] | 8.0k / 2026-11-06 [V] | Yes | 2D static diagrams from DSL | Limited | none | KaTeX | none | Diagram generation, not animation |
| **Idyll** | MIT [V] | 2.0k / **2023-02** [V] | Yes | 2D | Reactive variables | scroll-driven | KaTeX | none | Dormant |
| **Nicky Case "Nutshell"** | CC0 [V] | 626 / 2025-12 [V] | Yes | text embeds | n/a | n/a | n/a | n/a | Explorable-text embeds only |
| **Observable Plot / D3 / Plotly** | ISC / ISC / MIT [V] | healthy, all pushed in the last week [V] | Yes | 2D charts (Plotly has 3D) | Plot/D3 via your code; Plotly has sliders+frames | Plotly animation frames with a slider | n/a | none | Data charts, not geometric explainers |
| **GeoGebra** | Non-commercial licence (Wikipedia snippet and licence page [S]); repo shows no SPDX [V] | 2.4k / 2026-11-05 [V] | Yes | 2D+3D | Excellent | none | yes | none | **Avoid for a commercial product** |
| **Desmos API** | Proprietary [S] | n/a | Yes | 2D | Excellent | n/a | yes | none | Avoid (lock-in, ToS) |
| **Generative Manim / Math-To-Manim / TheoremExplainAgent / Code2Video** | Apache-2.0 / MIT / MIT / MIT [V] | 0.9k (2026-09) / 2.8k (2026-11) / 1.5k (**2025-07**) / 2.3k (2026-08) [V] | No: they emit Python Manim, render server-side to mp4 | 2D/3D | **None**: video output | None | LaTeX | mp4 | Useful prompts/pipelines/eval ideas (Code2Video arXiv 2510.01174: reported +40% over direct code gen [S]); not an interactive layer |
| Manim MCP servers / `manim-video` skills | various [S] | n/a | Server-side | | | | | mp4 | Only for the mp4 path |
| Revideo | MIT [S]; GitHub API returned "moved permanently" so repo status unverified | ? | | | | | | | Do not rely on it until checked |

## 2. Licence-safety notes (product must be permissive)

- **Remotion**: not OSI. Hosted SaaS where the tutor's agent makes videos = "automation"/"prompt-to-video app", which falls under the paid Automators tier (>=$100/mo) once the company has more than 3 people. Self-hosted open source distribution also pulls users into its terms. Avoid in the core.
- **GeoGebra / Desmos**: non-commercial / proprietary. Avoid.
- **ManimGX**: code is MIT, but the *native wheels are GPL-3.0-or-later as a whole* (x264) and bundle FFmpeg LGPL. Fine as a separate server-side process you shell out to for mp4 if counsel agrees; do not link it into the product or ship its wheels. Browser build (npm) licence composition not checked; verify before use.
- **JSXGraph**: LGPL-3.0; skip unless you need its geometry (Mafs/own code covers it).
- **GSAP**: free for commercial use per snippet but proprietary text; not needed anyway.
- Safe: manim-web, three.js, KaTeX, MathJax, Mafs, Motion Canvas, Plotly, D3/Plot, marimo (all MIT/Apache/ISC [V]).
- Lumen has no licence: legally "all rights reserved"; cannot copy code, only learn from the idea.

## 3. What is genuinely missing (needs custom code)

Nothing found combines all of: LLM-authored declarative spec + learner-facing live parameters + deterministic scrub timeline + 2D/3D + mp4. Specifically:

1. **A declarative, validated scene spec (JSON/Zod/JSON-Schema)** that the agent writes instead of free-form JS. Needed for safety (no arbitrary code execution from a model inside a learner's browser; sandboxing iframes otherwise), diffability, and repair loops. Lumen proves the idea; no permissive implementation exists. manim-web and ManimGX accept *code*, not data.
2. **Pure-function-of-time rendering** (`state = f(spec, params, t)`) so scrubbing, stepping and mp4 export are the same code path. manim-web's `await scene.play()` imperative model is replay-driven; scrubbing quality and parameter changes mid-animation were not verified.
3. **Parameter binding layer**: spec declares `params: {k: {min,max,default}}`, expressions reference them, a slider re-evaluates. Mafs has this for 2D static; nothing joins it to a timeline or to 3D.
4. **Step/narration structure**: named steps with pause-points, captions, "predict then reveal" checks, and logging of learner interactions to Ekalavya's item_id/outcome loop (product-specific, always custom).
5. **Render-check loop for the agent**: headless screenshot of a spec at chosen times to catch overlapping/off-screen elements (ManimGX `manimgx inspect` is a model; build with Playwright).
6. **Server mp4**: either headless Chromium frame capture of the same player (simple, same code path) or ManimGX/Manim CE in a separate process for fancier output.

## 4. Ranked recommendation

Fit constraint: Ekalavya is FastAPI + inline JS (no React build), so ESM-from-CDN libraries fit better than React-only ones.

1. **Thin custom layer on top of manim-web + KaTeX (+ three.js already inside manim-web). Effort: ~2-4 weeks for a v1.** Define a small JSON spec (objects, steps, params, camera). Write one interpreter that builds manim-web mobjects, drives time itself via the player/scrub API, wires sliders to params, and logs interactions. mp4 via manim-web's WebCodecs export, or headless Chromium capture. Risks to check in a 1-2 day spike before committing: scrub accuracy, whether animations can be re-evaluated on parameter change, bundle size, and single-maintainer bus factor (mitigation: MIT, pin version, vendor it).
2. **Fallback / hybrid for pure "math playground" lessons: Mafs (needs React island) or small hand-rolled SVG + KaTeX for sliders on 2D plots, and bare three.js for 3D.** Lowest dependency risk, but you rebuild timeline semantics yourself.
3. **Server-side mp4 only path: agent writes Manim CE Python (use Generative-Manim/Math-To-Manim/Code2Video prompts and eval ideas), render offline.** Reuse as-is, but not interactive, so it does not meet the main goal.
4. **Full custom engine**: not justified; the only reason would be if the spike shows manim-web cannot scrub deterministically, in which case the fallback is writing the pure `f(spec, t)` renderer on three.js + canvas/SVG (est. 6-10 weeks). Lumen's architecture is the design reference.
5. **Do not use**: Remotion (licence), GeoGebra/Desmos (licence), Theatre.js/MathBox/Idyll (dormant), Lumen code (no licence, 0 stars).

Honest uncertainty: manim-web claims 429/429 ManimCE symbols and scrub/drag features from its own README; I did not run it. ManimGX in-browser interactivity is not documented beyond "embed a scene". Check both in a spike.

## Sources
- https://github.com/maloyan/manim-web , https://maloyan.github.io/manim-web/
- https://github.com/academa-labs/manimgx , https://manimgx.academa.ai/llms.txt
- https://github.com/Dhanesh-Pottekula/Lumen
- https://www.remotion.dev/docs/license/pricing
- https://github.com/greensock/gsap-skills (GSAP licence snippet)
- https://www.geogebra.org/license ; https://en.wikipedia.org/wiki/GeoGebra
- https://arxiv.org/html/2510.01174v1 (Code2Video)
- GitHub REST API (api.github.com/repos/...) for all stars/licence/push dates, queried 2026-11-07
