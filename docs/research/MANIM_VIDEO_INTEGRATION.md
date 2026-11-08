# Manim explainer videos in Ekalavya: feasibility research

Researched 2026-11-06. Read-only on the repo. Web claims are cited inline. Anything I did not verify firsthand is marked.

## Verdict (short)

Possible, yes. Worth doing as a video-first feature: not yet. Recommended order:

1. **P0:** render ManimCE or ManimGX scenes inside the existing bwrap jail, behind one async tool. Show the result as a `<video>` artifact.
2. **P0.5 (arguably better value):** have the tutor emit interactive HTML/SVG/KaTeX step-reveal "visual" artifacts. The repo already supports these (`viz`/`html` artifacts in a sandboxed iframe). Passive video teaches less than interactive visuals.
3. **P1+:** ManimGX or browser rendering.

Hard parts, in order: (a) sandboxing LLM-written Python in multi-user mode, (b) render-repair reliability and layout quality (overlaps, off-screen objects), (c) per-render cost and CPU on a 2-4 vCPU VPS, (d) pedagogy, since passive video is the weakest mode.

## 1. ManimGX (primary subject), with ManimGL and ManimCE as comparisons

**Verified directly from the GitHub API and docs (2026-11-06):** repo https://github.com/academa-labs/manimgx, owner academa-labs (an Organization), created 2026-10-05, last push 2026-11-02, 2,573 stars, 186 forks, 37 open issues, SPDX license MIT (wheels GPL-3.0-or-later as a whole, see below), default branch `main`. Only two releases so far: v0.1.0 and v0.1.1, both on 2026-10-07 (v0.1.1 fixes GPU validation failures when meshes with materials share a scene with other objects). Docs: https://manimgx.academa.ai (Quickstart, Learn guide incl. "Coming from Manim CE", Reference, Gallery, Changelog). The "Coming from Manim CE" page does not enumerate the differences or the unsupported features, so compatibility must be tested with our own scenes. A container image on GHCR is linked from the docs, but I saw no setup details. The docs list no MCP server or Claude skill. Agent integration is via `llms.txt` (paste a setup prompt into Claude Code, Codex or Cursor), the `inspect` command, and `self.say()` voiceover. Render defaults to 1080p60 MP4, and I could not find documented quality or resolution flags (the llms.txt says drafts should use a lower resolution and frame rate, so check `manimgx render --help`).

| Project | What | Version / date | License | Install needs |
|---|---|---|---|---|
| **ManimGX** (academa-labs/manimgx) | Rust + wgpu engine exposing the ManimCE Python API, pitched at agents | 0.1.1, 2026-10-07 (about a month old) | Own code MIT. **Native wheels GPL-3.0-or-later as a whole** (bundled x264). FFmpeg is LGPL | Python **3.13+**, `pip install manimgx`. No LaTeX (Typst + mitex). No system ffmpeg. About 210 MB release |
| **ManimCE** (`manim`) | Community fork, Cairo (CPU) renderer, the stable choice | v0.22.x per official docs (older trackers say 0.21.0) | MIT (not re-verified on the repo) | Pango/Cairo dev headers on Linux. LaTeX only for `Tex`/`MathTex`. ffmpeg not needed since v0.19 (pyav), per a DeepWiki summary |
| **ManimGL** (`manimgl`, 3b1b) | The original, OpenGL, interactive | 1.7.2, Dec 2024. Reportedly fails at import under setuptools >= 81 | MIT | FFmpeg, OpenGL, optional LaTeX, Pango |

Sources:
- ManimGX PyPI: https://pypi.org/project/manimgx/
- ManimGX GitHub: https://github.com/academa-labs/manimgx
- Agent guide: https://manimgx.academa.ai/llms.txt
- Review with caveats: https://explainx.ai/blog/manimgx-agent-animation-engine-rust-gpu-guide-2026
- ManimCE docs: https://docs.manim.community/en/stable/index.html
- Install FAQ: https://docs.manim.community/en/stable/faq/installation.html
- ManimGL vs ManimCE overview: https://www.ailinklab.com/en/opensource/manim/

**Notes that matter for us**
- ManimGX is billed as the "animation engine for agents". It ships `manimgx inspect scene.py`, which runs the scene without video, lists each `play` with its source line, flags text overlaps, and writes a storyboard PNG (not every frame is checked). Exit status 1 means problems. That is a built-in pre-render lint step for an LLM repair loop.
- Time advances only in `self.play` and `self.wait`. Objects should stay within x in [-7,7], y in [-4,4]. Some names differ from ManimCE (for example `Create`).
- It is not a drop-in ManimCE replacement. The docs have a migration page, and the API is expected to change.
- **Headless:** with no GPU it falls back to CPU, and Linux wheels bundle Mesa lavapipe (software Vulkan). The one-machine benchmark (36 s of 1080p60 in 3.1 s on an M4 Pro) is the maintainers' own and not independently verified. There is **no published CPU-only or VPS benchmark**. Lavapipe on 2-4 vCPUs will be much slower than the headline. Benchmark before committing.
- **Python 3.13+** may differ from this project's pinned Python. Check `requires-python` in `pyproject.toml`. An isolated `uv tool` environment avoids the conflict.
- **GPL wheels:** the project's own wheel notes say to take legal advice before shipping them in a closed hosted product. Self-hosting for your own users is probably fine, but decide on purpose.
- **Voiceover:** `self.say()` defaults to ElevenLabs (an external paid API) or fal.ai. This is optional. Captions or VTT without TTS is fine at first.
- ManimCE on a small VPS: CPU rendering at `-ql` (480p15) is fast, roughly seconds to tens of seconds for a simple scene. `-qm` and `-qh` are many times slower, and `MathTex` needs a LaTeX install (about 0.3 to 4 GB). I found no authoritative per-scene timing, so treat these as estimates. Benchmark on the target VPS.
- Roughly 30-60 s of 720p30 video is plausible in a minute or two on 2 vCPUs with ManimCE. Memory is about 0.5-1 GB per render, so cap concurrency at 1 or 2 renders.

## 2. Can an LLM write and render Manim reliably?

Yes with a repair loop, no one-shot.

- **TheoremExplainAgent** (Manim, o3-mini agent): 93.8% render success reported. Success is "extremely low" without retries. With up to 5 retries it reaches about 90%. https://arxiv.org/pdf/2502.19400
- **Code2Video** (NUS, ICML 2026): Planner, Coder (scope-guided auto-fix), Critic (VLM looks at frames for layout). It reports about +40% on a TeachQuiz metric over direct code generation, and uses parallel scene rendering to cut generation time from 86.6 to 15.4 min. https://arxiv.org/abs/2510.01174
- **2026 RL/fine-tuning study:** Qwen3-Coder-30B + GRPO reached 94% render success. ManimBench LoRA small models reached only about 62%. https://arxiv.org/html/2604.18364v1 and https://link.springer.com/chapter/10.1007/978-3-032-07938-1_26
- **Tooling that exists** (I saw only search snippets, not the repos):
  - paulnegz/manim-mcp (text to code to video, CLI, agent, and MCP server)
  - zcsabbagh/manim-mcp (rule-based code fixes, ElevenLabs)
  - abhiemj/manim-mcp-server (minimal, no repair logic)
  - Claude skills/plugins: horse-3903/manim-skill, vumichien/manim-skill
  - Search: https://github.com/paulnegz/manim-mcp and https://github.com/horse-3903/manim-skill

**Failure modes**
- Wrong or removed API names (ManimCE vs ManimGL vs ManimGX, deprecated calls such as `ShowCreation`).
- LaTeX errors in `MathTex` (escaping, missing packages).
- Overlap and off-screen layout (the usual "renders but looks bad" case).
- Timing: scenes that run too fast or too slow.
- Infinite loops and huge meshes.
- Math or visual content that is wrong while the video renders fine. **A render is not correct**, and a learner can absorb a confident wrong animation.

**Repair loop pattern**
1. Plan: a short storyboard in JSON (scene per concept).
2. Generate: code for each scene.
3. Lint: `manimgx inspect`, or an AST check for ManimCE.
4. Render at low quality.
5. On error, feed the traceback (last 40 lines) and the failing line back to the model. Cap at 3-5 attempts.
6. Optional: sample 3-4 frames and send them to a vision model to flag overlap.
7. Final render at higher quality.

**Cost (rough, my estimate)**
- A 5-scene video is about 5 generations of 1-2k output tokens, plus roughly 1-2 repair passes each, plus an optional critic. Expect a few tens of thousands of tokens per video: cents on a cheap model, more on a frontier one.
- Wall-clock is dominated by render and repair, so about 1-5 minutes. This must be an async job.

**Prompt and skill patterns that help**
- Pin one library and version in the prompt.
- Give a 2-3 scene few-shot example.
- State a fixed canvas and safe region.
- List banned imports.
- Require `construct()` and a single `Scene` class.
- Prefer `Text`/`MathTex` with short strings.
- Use a named color palette.
- Keep one idea per scene, with 5-10 s per beat.

## 3. Security: rendering LLM code is arbitrary code execution

The repo already has the right building block: `src/eklavya/sandbox.py` runs untrusted Python with a clean env, a throwaway workdir, a CPU rlimit and wall timeout, and an optional **bubblewrap jail** (`--unshare-all`, so no network, read-only system and venv, only the workdir writable). It is used for `run_bash` and grading.

**What to reuse for Manim**
- Generalize `_bwrap_argv` to run `python -m manim` or `manimgx render` as the inner command.
- It needs more: a larger rlimit on CPU and address space, the manim package and fonts on the read-only binds, and a writable media dir. Note the `_CPU_SECONDS = 30` default is too small for a render; use a separate render profile.
- Copy only the finished mp4 out of the workdir.

**Recommended design for multi-user**
1. **Render worker as a separate process (or container) with no secrets.** `bwrap --unshare-all` (so no network), read-only binds, clean env, tmpfs workdir, `RLIMIT_AS` of about 2 GB, `RLIMIT_CPU`, `RLIMIT_FSIZE`, `RLIMIT_NPROC`, and a wall timeout of 120-180 s. Kill the whole process group.
2. **One render at a time per user, and a global concurrency of 1-2.** A job queue with a SQLite `jobs` table in the per-user home.
3. **Static pre-checks before execution:** AST check with an import allowlist (`manim`/`manimgx`, `math`, `numpy`, `random`, `itertools`, `typing`). Reject `import os/sys/subprocess/socket`, `open`, `eval`, `exec`, `__import__`, and dunder attribute access. This is defense in depth only. The bwrap jail is the real boundary, because Python AST allowlists are bypassable.
4. **Per-user quotas:** renders per day, max scenes and duration, disk quota per user.
5. **Where a jail is unavailable** (macOS dev, no `bwrap`): disable the feature rather than fall back to unjailed execution. This is a hard rule for LLM-written code that can also be influenced by prompt injection from the learner's text or fetched web pages.
6. For stronger isolation on a shared VPS: rootless Podman or Docker with `--network none --read-only --cap-drop ALL --pids-limit --memory --cpus`, or gVisor. Cost is image size (ManimCE + Cairo/Pango + LaTeX is large; ManimGX is leaner).

**Safer alternatives to running free-form Python**
- **Restricted scene DSL (JSON):** the LLM emits `{scenes:[{title, narration, objects:[...], steps:[...]}]}` and trusted code builds the Manim scene from a fixed template library (axes + function plot, equation transform, number line, graph walk, array/pointer trace for algorithms, matrix ops). Output is predictable, safe to render outside a jail, and cacheable. Cost: less expressive, and you must write the templates. This is the best P1 for a tutor teaching code and data structures.
- **Browser-side rendering:** manim-web (TypeScript port, Canvas/WebGL, KaTeX) renders client-side with no server execution, and could run inside the existing `allow-scripts` iframe. It is a new, small project with a partial LaTeX subset. https://github.com/maloyan/manim-web and https://news.ycombinator.com/item?id=47155375. ManimGX also ships an npm/WebGPU path where Python runs in Pyodide, which is attractive but WebGPU and the project's age make it an experiment. **Caveat:** Pyodide still executes LLM Python, but in the learner's browser sandbox, not on your server.
- **Motion Canvas:** TypeScript, nice editor, but maintenance is unclear (one HN comment says no commits since Dec 2024; not verified). I would not pick it.
- **Hand-authored or templated animated SVG, KaTeX step reveal, JS-driven `<canvas>`:** no server rendering at all.

## 4. How to show it in the web app

**Current state of the repo (read-only inspection)**
- `webapp.py:194-217` mounts `/static` via `StaticFiles` (`_CorsStatic`).
- Artifacts: `artifacts.py` has kinds `markdown|code|viz|html`. The tutor just writes files under `workspace/artifacts/<pillar>/<name>.<ext>` and `artifact_import` auto-imports them (comment in `tools.py:1175-1179`). `viz`/`html` open in a sandboxed iframe (`webapp.py:2745-2755`, `sandbox="allow-scripts"`).
- Agent tools are listed in `AGENT_TOOLS` (`tools.py:1184`), plain Python functions.
- Rate limit helper: `ratelimit.allow(key, rate, per, burst)` (used in `/api/stream`).
- Per-user isolation: `config.user_home(uid)` and the `_current_home` contextvar.

**Serving video**
- Store `workspace/media/<sha256>.mp4` plus `<sha256>.jpg` poster and an optional `.vtt`.
- Add `GET /api/media/{name}` that does `_require_owner`-style checks on the user's home, then returns Starlette `FileResponse` (supports `Range` since Starlette 0.39, and the repo pins 1.3.1 so that is covered; verify by testing a seek). Set `Content-Type: video/mp4`, `Accept-Ranges`, and `Cache-Control: private, max-age=...`. Do **not** mount per-user media under public `/static`.
- Encode H.264 `yuv420p` with `-movflags +faststart` so playback starts before the full download. Manim's default output already uses H.264 in most configs, but confirm with `ffprobe`.
- Frontend: add a new artifact kind `video` (or a `media` JSON artifact referencing the file). Render `<video controls preload="metadata" poster=...>` with `<track kind="captions" src=...vtt>`. A sandboxed iframe is not needed for a plain `<video>`, and `video/mp4` from our own origin passes CSP.
- Captions: write VTT from the narration text per scene (timestamps from scene durations). This also improves accessibility.

**Tool shape**
- Single tool: `make_explainer(topic: str, outline: str) -> str`. It validates input, checks the quota and rate limit, inserts a job row (`queued`), and starts a background worker thread or process. It returns a job id and a message such as "Rendering, I'll show it when ready."
- Sync-over-agent is a bad idea: it blocks the LangGraph turn for minutes.
- Progress: poll `GET /api/jobs/{id}` (simplest, fits the current NDJSON stream style) or SSE. Polling every 2 s is enough for P0. When the job is done, the worker writes the artifact row, and the UI's existing artifact refresh picks it up.
- Cache by `sha256(normalized_storyboard + engine_version + quality)`. Identical requests reuse the file, which also gives cross-user dedup if you want it (opt-in, since content is generic).
- Caps (config-driven): for example 5 renders/day/user, max 6 scenes, max 90 s, max 50 MB per video, 200 MB per user, LRU eviction of the oldest.
- Add the tool to `AGENT_TOOLS` only when the render backend passes a startup self-check (`_jail_ok()` plus manim importable). Otherwise leave it out so the model never offers it.
- Prompt guidance (in `prompts.py`): when to use (concept the learner has stalled on twice, a visual-spatial idea such as recursion trees, gradient descent, attention, or a proof), and when not (anything the learner should *do*).

**Lighter alternatives that often beat video**
- Interactive `viz` artifacts with Chart.js sliders (already supported).
- KaTeX step-by-step derivation with a "next" button (KaTeX is already served for the sandboxed iframe).
- Step-through code tracer (state of variables at each line) generated from a real `run_python` trace. For a coding tutor this is probably the highest-value visual, and it is deterministic and cheap.
- SVG/Canvas diagrams with predict-then-reveal.
- Manim-to-SVG: ManimCE can render to SVG frames, but only static or per-frame output. Limited value over hand-written SVG.

## 5. Pedagogy

- Passive viewing is weak compared with active processing. A meta-analysis of active strategies in video learning (46 articles, 54 studies) found positive effects for active vs passive on retention (g = 0.33), comprehension (g = 0.28) and transfer (g = 0.43). https://www.sciencedirect.com/science/article/abs/pii/S1747938X25000454
- A 2025 meta-analysis of Mayer's multimedia principles reported that active learner involvement matters more than design tweaks. https://www.sciencedirect.com/science/article/pii/S1747938X25000673
- Segmenting (learner-paced chunks) has small to medium effects on retention and transfer, from a meta-analysis of 56 investigations. https://maria-wirzberger.de/wp-content/uploads/2019/01/Rey2019_Article_AMeta-analysisOfTheSegmentingE.pdf
- Signaling helps (d about 0.38 in one meta-analysis; secondary source).
- Caveat: these are on general video learning. I found nothing specific to AI-generated Manim video.

**Implication for Ekalavya**
- Use video as a primer for spatial or dynamic concepts (recursion, gradient flow, attention), 30-90 s, segmented into scenes, followed by a **prediction or retrieval question** the tutor grades.
- Do not use it as the main teaching path. It fits the product's "teach, then test" philosophy only if a check follows.
- Auto-generated visuals can be subtly wrong. Treat them as unverified content, label them, and let the learner flag errors (the existing `/api/feedback` can carry that).

## 6. Recommended phased plan

**P0: smallest viable (about 3-5 days)**
- Day 0 spike: install `manimgx` in an isolated Python 3.13+ env on the target VPS, render 3 sample scenes (2D equation, graph, one 3D) on CPU, record wall time and RSS; compare with ManimCE `-ql`. Pick the engine from the numbers.
- Backend: `render_scene(code)` using the bwrap jail with a render profile (higher limits, no network), the chosen engine (ManimGX with `inspect` first, or ManimCE `-ql`), single scene, 60 s wall cap. Fail closed if the jail is inactive.
- One tool `make_explainer(topic, outline)` returning a job id. Single-scene or few-scene. The model writes the code itself; the tool wraps lint, render, and 3-attempt repair.
- `GET /api/media/{hash}.mp4` with Range, a poster, and a `video` artifact kind in the Library/Canvas.
- Quotas and rate limit. A feature flag, off by default in multi-user mode until the jail is verified on the VPS.
- Deps: `manim` (or `manimgx`), Pango/Cairo headers or the ManimGX wheel, bwrap on the VPS.
- Risks: render time on a small VPS, repair-loop flakiness, disk growth.

**P1 (about 1-2 weeks)**
- Storyboard JSON, per-scene rendering, `manimgx inspect` or a frame-critic pass, VTT captions, SSE progress, content-hash cache, per-user disk quota and eviction.
- Add the trusted-template DSL for the common cases (function plot, array trace, graph walk) so most videos need no free-form code.
- Add a post-video check question wired into `grade_and_record`.
- Benchmark ManimGX on lavapipe on the real VPS vs ManimCE. Switch only if it wins and the GPL point is acceptable.

**P2 (open-ended)**
- Browser-side rendering (manim-web or ManimGX WASM) to remove server cost and server-side code execution.
- Optional TTS voiceover (ElevenLabs or a local model), with its cost and privacy implications.
- Cross-user cache, a learner "regenerate with feedback" loop, and VLM critic.

**Biggest risks**
1. Sandbox escape or resource exhaustion in multi-user mode. Mitigate with bwrap, separate profile, quotas, fail closed.
2. Wrong-but-polished explanations.
3. Unpredictable render time and cost on 2-4 vCPUs (ManimGX CPU numbers do not exist yet).
4. ManimGX is days-to-weeks old (0.1.x, API expected to change, GPL wheels). Run a 1-day spike on the target VPS first: if lavapipe renders a 30-60 s 720p scene in an acceptable time, ManimGX is the better P0 (no LaTeX, no system libs, built-in `inspect` lint). If not, fall back to ManimCE at `-ql`.
5. Low learning value if used passively. Pair with prediction questions, and consider the code tracer and interactive viz first.
