# Ekalavya 🏹

**An agentic AI coding tutor that teaches you, tests you, and refuses to let your skills atrophy.**

> स्वाध्याय · साधना · सिद्धि — *self-study · devoted practice · mastery*

<p align="center">
  <img src="docs/screenshots/demo.gif" width="94%" alt="Highlights of a real session: choose a mode, submit code to the sandbox and approve the run, the guru shows the code was right only 1 time in 8, the fix is recorded, a lesson opens in the Canvas, the guru draws a 3D loss surface that the learner turns, re-runs with a bigger learning rate and opens full-size in the Canvas, the Forest of Mastery, the 'Am I actually getting better?' panel, and the anti-cheat penalty for a pasted answer">
  <br>A real session on a demo account, 48 seconds of highlights. <a href="docs/screenshots/demo.mp4">Watch the full 2 minutes 50 seconds</a>.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white" alt="Python 3.11 | 3.12">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License">
  <img src="https://img.shields.io/badge/agent-LangGraph%20%C2%B7%20deepagents-1C3C3C" alt="Built on LangGraph deepagents">
  <img src="https://img.shields.io/badge/providers-Claude%20%C2%B7%20OpenAI%20%C2%B7%20GLM%20%C2%B7%20MiniMax%20%C2%B7%20Qwen%20%C2%B7%20Kimi-6E56CF" alt="Multi-provider">
  <img src="https://img.shields.io/badge/MCP-server-orange" alt="MCP server">
</p>

<table>
<tr>
<th width="33%">🌐 In the browser</th><th width="33%">⌨️ In the terminal</th><th width="33%">🤖 From any agent (MCP)</th>
</tr>
<tr>
<td><a href="docs/screenshots/arena.jpg"><img src="docs/screenshots/arena.jpg" alt="The Arena: the guru's Socratic chat beside a real code editor"></a></td>
<td><a href="docs/screenshots/tui.jpg"><img src="docs/screenshots/tui.jpg" alt="The full-screen terminal app"></a></td>
<td><a href="docs/screenshots/mcp.jpg"><img src="docs/screenshots/mcp.jpg" alt="Claude Code calling Ekalavya's MCP tools: session brief, progress, focus, then a first question"></a></td>
</tr>
<tr>
<td><code>eklavya serve</code><br>chat, editor, canvas, forest map, progress</td>
<td><code>eklavya practice</code> · <code>eklavya tui</code><br>the same tutor, the same record</td>
<td><code>claude mcp add ekalavya -- eklavya mcp</code><br>Claude Code, Cursor or any MCP client teaches; Ekalavya keeps the score</td>
</tr>
</table>

## Watch it catch a bug

In the session above, the learner writes `first_unique(s)` and loops over `set(s)` to find the first character that appears once. The tests pass. The guru doesn't stop at a green tick: it runs the same code under eight different hash seeds and gets the right answer once in eight, because a set has no order. It asks for a diagnosis before a fix. Then it checks the fix across twelve seeds, records it as an unaided attempt, and writes the lesson into the learner's library.

None of this is scripted. It is the model's own output from a real session.

<table>
<tr>
<td width="50%"><a href="docs/screenshots/grading.jpg"><img src="docs/screenshots/grading.jpg" alt="The guru reruns a passing solution under eight hash seeds and finds it right once"></a><br><b>A pass that was luck.</b> The guru tests the code it was handed, then asks why it failed.</td>
<td width="50%"><a href="docs/screenshots/lesson.jpg"><img src="docs/screenshots/lesson.jpg" alt="The lesson the guru wrote: order guarantees, dict versus set"></a><br><b>The lesson it leaves behind.</b> Written into the Canvas and kept in your library.</td>
</tr>
</table>

## What it is

Ekalavya is a coding-and-learning tutor built on a **LangGraph agent** that teaches you Socratically, drills you daily on your weakest spots, grades your code in a **sandbox against hidden tests**, and tracks the one metric that actually matters: **what you can do *unaided***. It runs three ways on the same data: a browser app (`eklavya serve`), the terminal (`eklavya practice` or the full-screen `eklavya tui`), and an **MCP server** that lets any coding agent (Claude Code, Cursor, …) run your sessions while Ekalavya keeps the record.

It's named after the self-taught archer from the Mahābhārata — an outsider who was turned away from the school and mastered the craft alone in the forest. (More on why, below.)

## The philosophy — honest, unassisted skill

I built this because AI quietly took the joy out of coding for me. The good part of programming was always the struggle — wrestling a hard problem until it clicks. Reaching for an assistant every time skips the struggle, and the struggle was where the learning lived.

There's now hard evidence this isn't just nostalgia: an AI that **hands you answers** measurably erodes real ability, while an AI that **forces you to retrieve and reason** builds it. So Ekalavya is deliberately built as the second kind. It tracks your **AI-off ability** as the headline number, gates the illusion of knowing, and — Souls-style — penalises pasted answers. Anti-atrophy is the whole point.

## Features

- 🧠 **Agentic tutor on LangGraph deepagents** — the teaching brain is an agent; everything that must be reliable (running code, grading, ratings, scheduling, streaks) is plain Python it calls as tools. The agent decides *when*; the tools decide *what actually happens*, so your record never depends on a model remembering.
- 🔒 **Tamper-proof grading** — your code runs in a **sandbox** against hidden tests, with deterministic graders for code/output, symbolic equivalence (SymPy) for maths, and a rubric judge for open-ended work. The tutor must supply a reference solution that passes its own tests *before* you're graded — so it can't fake an outcome or grade you against broken tests. The guru can still change a rating directly with a database command, but only after you've seen and approved that exact command (say, to correct a rating you think is wrong).
- 🌳 **The Forest of Mastery** — a living skill-tree map, drawn live from your curriculum + attempts. Groves blossom as you master them, one lights up as your active focus, and a winding path climbs toward the temple. Not decoration: it *is* your progress.
- 📐 **Effectiveness / IRT benchmark** — a **frozen item bank the tutor never teaches from** yields a stable ability score (Rasch/1PL θ) — the non-circular "am I really improving?" ruler, separate from the drills.
- 📉 **AI-off vs AI-on gap tracking** — every attempt is tagged unaided or assisted, so you can watch your *unaided* accuracy trend and whether the gap is *closing*. The guardrail against dependency.
- 🟩 **A skill map coloured by evidence, not guesses** — each square is *untested* until you attempt it, then *learning*, *shaky* (your latest try was wrong), *solid* (right without help on two different days) or *mastered* (still right a month later). Onboarding's estimate only picks the starting difficulty; hover a square to see why it has its colour. XP is kept separate and only measures effort, so its ranks (Seeker → Regular → Committed → Devoted → Tireless → Unwavering) name how much you practise, never how good you are.
- ⚖️ **Multi-provider with failover + load-balancing** — Claude, OpenAI, GLM, MiniMax, Qwen and Kimi. Set several keys and a session auto-fails-over if one is down; flip `EKLAVYA_BALANCE=1` to spread new sessions round-robin.
- 🎮 **Game modes** — mock interviews, simulated company take-homes reviewed like the real thing, an "AI-allowed" interview (the assistant is deliberately imperfect — you're scored on how well you *use and verify* it), plus blitz/gauntlet/boss drills.
- 🧪 **Labs** — 45 small multi-file codebases to debug, build or finish as a take-home, modelled on publicly reported interview rounds. Run the visible tests as often as you like, submit against hidden checks, or start a timed round. Search by firm, topic or kind, or ask the guru to write one for you.
- 📰 **Your Path and the Feed** — follow YouTube channels and playlists, blogs, subreddits, X accounts and paper topics. New items are read daily, sorted into your skill map and ranked by your Now topics and projects; the best become short cards with one question each. Blogs work out of the box; the other sources need the `ws` command from [web-search-mcp](https://github.com/govinda610/web-search-mcp).
- 🧭 **Vision, goals and priorities** — you say where you want to end up (a *vision* with no deadline) and your long, medium and short goals. Tracks are set to Now, Next, Later or Paused, each with its reason, and practice draws from what is Now. A warning shows when a track sits ahead of its prerequisite, unless its reason already explains why.
- 📚 **Artifacts library** (the Scriptorium) — durable lessons, code, HTML, and visuals the tutor authors, grouped by pillar and kept for you.
- 📄 **Notes on your PDFs** — open a book or paper from the Library, read it beside a notes panel, and keep notes page by page. They are saved as plain markdown in your workspace, and the tutor reads them, so a question you wrote on page 40 can become tomorrow's drill.
- 👥 **Multi-user with per-user isolation** — each account gets its own SQLite home; a user's workspace can never read another's data or the account table.
- 🏆 **Opt-in leaderboard with the Eklavya Score** — a privacy-safe board (public handle only, never email/name) ranking opted-in learners by a transparent composite: 40% unassisted skill · 20% mastery · 20% XP · 10% streak · 10% achievements.

## A look around

Every screen below is a throwaway demo learner, "Arjun", not real data.

<table>
<tr>
<td width="50%"><a href="docs/screenshots/chooser.jpg"><img src="docs/screenshots/chooser.jpg" alt="The chooser: your Now groves, ten modes, and 'Ekalavya picks'"></a><br><b>What shall we work on?</b> Your Now groves, ten modes, or let Ekalavya pick your weakest spot.</td>
<td width="50%"><a href="docs/screenshots/forest.jpg"><img src="docs/screenshots/forest.jpg" alt="The Forest of Mastery atlas"></a><br><b>The Forest of Mastery.</b> Every track by stage, its prerequisites, what is learned, and where you are.</td>
</tr>
<tr>
<td><a href="docs/screenshots/getting-better.jpg"><img src="docs/screenshots/getting-better.jpg" alt="Am I actually getting better: benchmark ability, unaided accuracy over time, the dependency gap, ability trajectory"></a><br><b>Am I actually getting better?</b> A frozen benchmark the tutor never teaches from, unaided accuracy over time, and the gap between your work with and without AI.</td>
<td><a href="docs/screenshots/maths.jpg"><img src="docs/screenshots/maths.jpg" alt="A probability answer checked two ways, with the maths typeset"></a><br><b>Maths, checked.</b> The guru verified this answer two independent ways, then asked for the derivation it skipped.</td>
</tr>
<tr>
<td><a href="docs/screenshots/mock-interview.jpg"><img src="docs/screenshots/mock-interview.jpg" alt="A mock interview: the rounds, their timing, and what is scored"></a><br><b>Mock interview.</b> A final-round loop built from your goals, with rounds, timings, and what each one scores.</td>
<td><a href="docs/screenshots/onboarding.jpg"><img src="docs/screenshots/onboarding.jpg" alt="Onboarding a new learner"></a><br><b>First visit.</b> A short interview about your work and goals; a résumé or LinkedIn PDF is optional.</td>
</tr>
<tr>
<td><a href="docs/screenshots/scene-3d.jpg"><img src="docs/screenshots/scene-3d.jpg" alt="A 3D loss surface the guru drew in chat, turned by hand, with gradient descent crawling to the minimum at learning rate 0.05"></a><br><b>Explainers you can turn.</b> Ask for an idea drawn and the guru writes an interactive scene: drag to orbit, step through it, move its sliders.</td>
<td><a href="docs/screenshots/scene-3d-lr.jpg"><img src="docs/screenshots/scene-3d-lr.jpg" alt="The same scene with the learning rate raised to 0.4: the descent path zig-zags across the valley"></a><br><b>Change it, see it.</b> The same scene at learning rate 0.4: the path now overshoots and zig-zags across the valley.</td>
</tr>
<tr>
<td><a href="docs/screenshots/canvas.jpg"><img src="docs/screenshots/canvas.jpg" alt="A step-through visualiser in the Canvas beside the chat"></a><br><b>The Canvas.</b> Step-through visualisers the guru writes, kept in your library.</td>
<td><a href="docs/screenshots/diagram.jpg"><img src="docs/screenshots/diagram.jpg" alt="A flowchart of a Python dict lookup, drawn in chat"></a><br><b>Diagrams in chat.</b> Flowcharts, sequence and state diagrams, and typeset maths, inline.</td>
</tr>
<tr>
<td><a href="docs/screenshots/priorities.jpg"><img src="docs/screenshots/priorities.jpg" alt="Priorities: vision, goals, and Now / Next / Later / Paused tracks"></a><br><b>Priorities.</b> Worked back from your vision: Now, Next, Later and Paused, each with its reason.</td>
<td><a href="docs/screenshots/leaderboard.jpg"><img src="docs/screenshots/leaderboard.jpg" alt="The opt-in leaderboard"></a><br><b>Leaderboard.</b> Opt-in, public handles only, ranked by the Eklavya Score.</td>
</tr>
<tr>
<td><a href="docs/screenshots/journey.jpg"><img src="docs/screenshots/journey.jpg" alt="Journey: milestones, a 12-week activity grid, and XP over time"></a><br><b>Your journey.</b> Milestones, twelve weeks of activity, and XP plotted by date.</td>
<td><a href="docs/screenshots/pdf-notes.jpg"><img src="docs/screenshots/pdf-notes.jpg" alt="Reading a PDF with page notes beside it"></a><br><b>Notes on your PDFs.</b> Read a book or paper and keep notes page by page; the tutor reads them too.</td>
</tr>
</table>

<details>
<summary><b>More screens</b>: overview, profile, library, settings, anti-cheat</summary>
<br>
<table>
<tr>
<td width="50%"><img src="docs/screenshots/overview.jpg" alt="Overview: effort rank, streak, unaided ability, calibration, today's quest and goals"><br><b>Overview.</b> Effort rank, unaided ability, calibration, today's quest and your goals.</td>
<td width="50%"><img src="docs/screenshots/profile.jpg" alt="Profile: what Ekalavya knows about you, editable"><br><b>Profile.</b> What Ekalavya knows about you, as plain markdown you can edit.</td>
</tr>
<tr>
<td><img src="docs/screenshots/library.jpg" alt="The Scriptorium: documents and artifacts by pillar"><br><b>The Scriptorium.</b> Your PDFs, and everything the guru wrote, grouped by track.</td>
<td><img src="docs/screenshots/settings.jpg" alt="Settings: cheat penalty, motion, voice, provider and model"><br><b>Settings.</b> Cheat penalty, guru voice, provider and model.</td>
</tr>
<tr>
<td><img src="docs/screenshots/anti-cheat.jpg" alt="Your Aim Faltered: the anti-cheat penalty"><br><b>Anti-cheat.</b> Paste a full solution into the editor or a drill chat (web, terminal, or reported over MCP) and the round is lost; type it yourself to reclaim it. It can be switched off, and then nothing is checked.</td>
</tr>
</table>
</details>

<details>
<summary><b>On a phone</b></summary>
<br>
<table>
<tr>
<td width="25%"><img src="docs/screenshots/phone-chooser.jpg" alt="Chooser on a phone"></td>
<td width="25%"><img src="docs/screenshots/phone-arena.jpg" alt="The guru's reply on a phone"></td>
<td width="25%"><img src="docs/screenshots/phone-forest.jpg" alt="The forest map on a phone"></td>
<td width="25%"><img src="docs/screenshots/phone-overview.jpg" alt="Progress on a phone"></td>
</tr>
</table>
</details>

## Why "Ekalavya"?

In the Mahābhārata, Ekalavya was a forest-dwelling Bhil boy who wanted to learn archery from Droṇa, the greatest teacher of the age. Droṇa turned him away — not for any lack of skill, but for *where he came from*: a tribal outsider, not a highborn prince. So Ekalavya went into the forest, shaped a clay statue of the guru who had refused him, and taught himself before it with such devotion that he surpassed the royal students who *were* let in. (The story ends in sacrifice — asked for his right thumb as the teacher's fee, he gave it without hesitation.)

I keep coming back to that story because I'm an outsider to this field too — my degrees are in economics, not computer science, and the formal doors stay mostly closed to someone with that background, however much of the work I've already shipped. So I'm doing what Ekalavya did: teaching myself the thing I was told I couldn't be taught. **This tool is for anyone in that position — the career-changers, the self-taught, the boundary-crossers learning it in the forest because the hall was closed to them.**

## Also in the box

- A one-time **Socratic onboarding** that maps where you're strong, where you're weak, and what you're building.
- **Spaced repetition (FSRS)** so concepts come back exactly when you're about to forget them. A review queue shows what's due (web, `/reviews` in the terminal, `review_queue` over MCP), and an opt-in daily email tells you when reviews are waiting.
- **Calibration scoring** — being confident *and wrong* (the illusion of knowing) costs you far more than an honest "I'm not sure."
- **Learns from your real code** — point it at a repo (`eklavya scan PATH`) and it tailors your practice to the frameworks you actually use.
- **Visual explanations** — interactive 2D and 3D scenes the guru writes on request (orbit them, step through them, drag their sliders), plus Mermaid flowcharts/sequence/class/state diagrams and KaTeX maths, rendered inline.

## Architecture

```
                    ┌──────────────────────────────────────┐
   Browser  ───────▶│  FastAPI / Starlette SPA (webapp.py)  │
                    │  · per-request tenant isolation       │
                    │  · signed-cookie auth (deployed)      │
                    └───────────────┬──────────────────────┘
   CLI · TUI ───────────────────────┤  (one account per terminal process)
   MCP client ── mcp_server.py ─────┤  (the other agent teaches; these tools keep the record)
                                    │
                    ┌───────────────▼──────────────────────┐
                    │  LangGraph deepagents (agent.py)      │  the teaching brain — decides WHEN
                    │  tamper-proof tools (tools.py)        │  the tools decide WHAT (grade, rate,
                    │  sandbox · graders · FSRS · Elo/IRT   │  schedule) — reliably, in plain Python
                    └───────────────┬──────────────────────┘
                                    │
        ┌───────────────────────────┼───────────────────────────┐
        ▼                           ▼                           ▼
  Provider layer            Per-user SQLite              Frozen benchmark
  (providers.py)            $DATA_ROOT/users/<id>/       (never taught from)
  Claude·OpenAI·GLM·Qwen…   eklavya.db + profile.md      θ ability ruler
  failover + balancing
```

State lives locally in SQLite (one home per user); the learner profile is a markdown file you can read. Anything Anthropic-compatible plugs into the provider layer.

## Quickstart

Needs **Python 3.11+** and [uv](https://docs.astral.sh/uv/). It talks to any Anthropic-compatible model endpoint — bring at least one provider key (GLM and/or MiniMax work great).

```bash
uv sync --extra agent --extra tui --extra web --extra mcp
cp .env.example .env          # add ONE provider key (e.g. EKLAVYA_GLM_API_KEY=...)
uv run eklavya doctor         # check Python, deps, providers, and state
uv run eklavya onboard        # one-time Socratic interview → your baseline
uv run eklavya serve          # the full web app → http://127.0.0.1:4646
# ...or stay in the terminal:
uv run eklavya tui
```

### Commands

| Command | What it does |
|---|---|
| `eklavya` | Just run it — onboards you on first run, else drops into practice |
| `eklavya serve` | The full web app (practice, editor, forest map, progress) — no terminal needed |
| `eklavya tui` | The immersive terminal UI, with a built-in code editor |
| `eklavya onboard` | One-time Socratic interview → your baseline mastery map |
| `eklavya practice --minutes N` | A plain-CLI practice session |
| `eklavya mock --minutes N` | A mock technical interview with an honest scorecard |
| `eklavya takehome --minutes N` | A simulated company take-home, reviewed like the real thing |
| `eklavya labs` | Multi-file labs in your own editor: `list`, `start`, `test`, `submit` |
| `eklavya collect` | Refresh what you follow (run daily by a timer on a server) |
| `eklavya assess` | An AI-off sitting on the frozen benchmark → your ability score θ |
| `eklavya scan PATH` | Tailor your pillars to a repo you work on (asks first) |
| `eklavya mcp` | Run as an MCP server so another agent can drive your practice |
| `eklavya doctor` | Check Python, dependencies, providers, and state |

Inside any terminal session, type `/` for commands (`/help`, `/stats`, `/goals`, `/priorities`, `/chats`, `/exit`); prefixes work, like the agents you already use. When the tutor reads your own state (for example looking up a curriculum concept with a read-only `sqlite3` query) it runs without asking, as in the browser; anything else asks first.

With several accounts on one machine, pick one with `eklavya --user you@example.com …` or `eklavya login`; `eklavya whoami` shows which account and data folder a command uses.

### Providers

GLM, MiniMax, Qwen and Kimi speak the Anthropic API, so the Claude client handles them with a different base URL and token. OpenAI uses its Responses API.

| Provider | Env var | Default model |
|---|---|---|
| GLM (z.ai) — default | `EKLAVYA_GLM_API_KEY` | `glm-5.2` |
| MiniMax | `EKLAVYA_MINIMAX_API_KEY` | `MiniMax-M3` |
| Qwen (Alibaba) | `EKLAVYA_QWEN_API_KEY` | `qwen3.8-flash` |
| Kimi (Moonshot) | `EKLAVYA_KIMI_API_KEY` | `k3` |
| Claude (Anthropic) | `EKLAVYA_ANTHROPIC_API_KEY` | `claude-opus-5-6` |
| OpenAI | `EKLAVYA_OPENAI_API_KEY` | `gpt-6.2-sol` |

Claude and OpenAI read only the `EKLAVYA_`-prefixed key, so an `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` you exported for other tools is never picked up and billed by surprise.

Set **one** and it just works. Set **several** and a session automatically fails over to the next configured provider if one is down or rate-limited. Add **`EKLAVYA_BALANCE=1`** to also spread *new* sessions round-robin across providers (entry load-balancing); the failover chain is always on regardless.

### Drive it from another agent (MCP)

Ekalavya can run as an [MCP](https://modelcontextprotocol.io) server (`uv sync --extra mcp`). Point a coding agent at it and *that* agent becomes the teacher, while Ekalavya keeps the real state: your profile, goals, priorities, ratings, reviews and graded attempts. Agents that connect get short teaching instructions (Socratic, confidence first, every answer through a grader), and a `practice_session` prompt with the full method.

| Tool | What it does |
|---|---|
| `session_brief` | Call first: profile, vision and goals, priorities, saved preferences, time since the last session, reviews due |
| `suggest_focus` · `get_progress` · `get_priorities` · `list_goals` · `get_curriculum` | What to work on and where you stand |
| `grade_and_record` | Grade a code drill in the sandbox against the agent's own tests and reference, and record it |
| `grade` | Grade any answer: code, numeric, symbolic, choice, or a written answer against a rubric |
| `record_attempt` · `schedule_review` | Record a self-assessed answer; schedule a gap for spaced review |
| `add_goal` · `get_questions` · `web_search` | Save a goal; real interview questions; live web search |

For Claude Code, available in every project:

```bash
claude mcp add -s user ekalavya -e EKLAVYA_USER=you@example.com -- /path/to/ekalavya/.venv/bin/eklavya mcp
```

or in an `.mcp.json`:

```json
{ "mcpServers": { "ekalavya": { "command": "eklavya", "args": ["mcp"],
                                "env": { "EKLAVYA_USER": "you@example.com" } } } }
```

`EKLAVYA_USER` picks the account (it can be left out when there is only one); `EKLAVYA_DATA_ROOT` points at a data folder other than `~/.eklavya-data`. Then ask the agent something like "start my Ekalavya practice".

<img src="docs/screenshots/mcp.jpg" width="80%" alt="Claude Code calling Ekalavya's MCP tools on a demo account">

## Self-host / deploy

Two postures, one codebase — they differ only by config:

- **Local self-host (default)** — a frictionless single account, no login ceremony.
- **Multi-user (hosted)** — `EKLAVYA_DEPLOYED=1` turns on full email+password auth, tenant-confined file reads, and the opt-in leaderboard. Behind nginx + certbot (HTTPS) with a systemd unit; the app port stays private.

The full walkthrough (systemd, nginx, certbot, backups, sandbox hardening) is in **[docs/DEPLOY.md](docs/DEPLOY.md)**.

### Providers and models

Built-in providers, each read from the first env var that is set:

| Provider | Env vars (first set wins) |
|---|---|
| `glm` (default) | `EKLAVYA_GLM_API_KEY`, `GLM_API_KEY`, `Z_AI_API_KEY` |
| `minimax` | `EKLAVYA_MINIMAX_API_KEY`, `MINIMAX_API_KEY` |
| `qwen` | `EKLAVYA_QWEN_API_KEY`, `QWEN_API_KEY`, `DASHSCOPE_API_KEY` |
| `kimi` | `EKLAVYA_KIMI_API_KEY`, `KIMI_API_KEY`, `MOONSHOT_API_KEY` |
| `claude` | `EKLAVYA_ANTHROPIC_API_KEY` |
| `openai` | `EKLAVYA_OPENAI_API_KEY` |

GLM is the default when its key is set; otherwise the first configured provider in `EKLAVYA_PROVIDER_ORDER` (default `glm,qwen,kimi,minimax`) is used, and the rest remain as failover.

**Settings** shows a Provider dropdown and, once a provider is pinned, a Model dropdown. The choice is saved per user in `settings.json` and used for that provider's requests; fallback providers still use their own default model. Switching provider resets the model to that provider's default. A model id that is not in the list is accepted and sent as-is, with the provider's `max_output`.

**Model discovery.** The list comes from `GET {base_url}/v1/models` (Anthropic shape: `{"data": [{"id": ...}], "has_more", "last_id"}`), sent with the provider's key and followed through up to 5 pages. The result is cached in memory for an hour. If there is no key, the endpoint is missing or the call fails, the built-in model list is used (a failure is retried after a minute).

**Custom providers.** Add providers without code changes in `providers.json` in the data root (`~/.eklavya-data/providers.json`), or at the path in `EKLAVYA_PROVIDERS`. Only Anthropic-compatible endpoints are supported. The file is re-read on each use, so edits apply without a restart.

```json
[
  {
    "key": "acme",
    "label": "Acme",
    "base_url": "https://llm.acme.example/anthropic",
    "token_env": ["ACME_API_KEY"],
    "default_model": "acme-1",
    "models": ["acme-1", "acme-2"],
    "max_output": 32768
  }
]
```

`key`, `base_url`, `token_env` (a name or a list of names) and `default_model` are required; `label`, `models` and `max_output` (default 32768) are optional. The file holds env var names, not keys. A built-in with the same `key` wins unless the entry sets `"override": true`. Invalid entries are skipped with a warning. The Settings page does not add providers or accept keys; edit the file.

## Configuration reference

Every variable is optional except a provider key. Full annotated list in [`.env.example`](.env.example).

| Variable | Purpose | Default |
|---|---|---|
| `EKLAVYA_GLM_API_KEY` / `EKLAVYA_MINIMAX_API_KEY` / `EKLAVYA_QWEN_API_KEY` / `EKLAVYA_KIMI_API_KEY` / `EKLAVYA_ANTHROPIC_API_KEY` / `EKLAVYA_OPENAI_API_KEY` | Provider credentials (set ≥1) | — |
| `EKLAVYA_PROVIDER` | Default provider to teach with | `glm` |
| `EKLAVYA_PROVIDERS` | Path to a custom `providers.json` | `<data root>/providers.json` |
| `EKLAVYA_BALANCE` | Round-robin new sessions across providers | off |
| `TAVILY_API_KEY` / `SERPER_API_KEY` | Web search for fresh interview questions | off |
| `EKLAVYA_VERIFY` | Self-check hallucination judge | on |
| `EKLAVYA_DATA_ROOT` | Where all state lives (parent of `users/`) | `~/.eklavya-data` |
| `EKLAVYA_DEPLOYED` | Hosted posture: full auth + isolation | off |
| `EKLAVYA_SECRET_KEY` | Signs session cookies (**required** when deployed) | — |
| `EKLAVYA_SIGNUP_APPROVAL` | New signups need owner approval | off |
| `EKLAVYA_TRUST_PROXY` | Trust `X-Forwarded-For` (behind a trusted proxy only) | off |

## Tech stack

FastAPI / Starlette · [LangGraph](https://github.com/langchain-ai/langgraph) + [deepagents](https://github.com/langchain-ai/deepagents) · LangChain (Anthropic-compatible clients) · SQLite (per-user) · [FSRS](https://github.com/open-spaced-repetition) spaced repetition · SymPy graders · Textual (TUI) · Typer + Rich (CLI) · argon2 password hashing · vanilla-JS SPA (Chart.js, KaTeX, marked, DOMPurify).

## Why it works — the science

Ekalavya isn't just gamified drills; every design choice traces to the learning-science literature. The core bet is counterintuitive but well established: **AI that hands you answers quietly erodes real skill, while AI that forces you to retrieve and reason builds it.**

- **Giving answers hurts durable learning.** In a randomized field experiment (~1,000 students), an unrestricted GPT-4 tutor raised *assisted* practice performance by ~48% but dropped *unaided* exam scores by **~17%** vs. controls — while a *safeguarded* tutor that gives hints instead of answers kept the gains **without** the harm ([Bastani et al., 2024](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4895486)). That safeguarded design is exactly what Ekalavya is (and why it penalises pasted code).
- **A well-designed tutor beats even great teaching.** A Harvard RCT (N=194) found a Socratic, scaffolded AI tutor made students learn **significantly more in less time** than an active-learning classroom — and feel more engaged ([Kestin et al., *Nature* 2025](https://www.nature.com/articles/s41598-025-97652-6)).
- **Retrieval practice + spacing are the most effective techniques**, and they *transfer* to new problems (retrieval beat rereading by **~24%** on transfer) ([Dunlosky et al.](https://www.kent.edu/psychology/all-study-strategies-not-created-equal-according-kent-state-researchers), [Nature Reviews Psychology](https://www.nature.com/articles/s44159-022-00089-1)). So Ekalavya schedules reviews with **FSRS** and makes you reproduce solutions from memory rather than reread them.
- **Worked examples help novices but slow experts** (the expertise-reversal effect), so Ekalavya shows the idiomatic solution as a reward for *new/weak* concepts and withholds it once you're strong ([worked-example effect](https://en.wikipedia.org/wiki/Worked-example_effect)).
- **The illusion of knowing is the key signal**, so confident-and-wrong costs you far more than an honest "I'm not sure."

It also bakes in **self-explanation**, **elaborative interrogation** ("why is this right?"), **interleaving** of old and new, and pushes past recall toward analysis and creation — the methods the evidence supports, and the ones that *feel* hard because they're the ones that work.

## Running the tests

```bash
uv run pytest        # fast, offline, no API key needed
```

There are also a few live checks under `scripts/` that hit a real model to verify the providers and the end-to-end grading loop, and a click-through check of the whole web app at four screen sizes:

```bash
uv run python scripts/e2e_crawl.py --base http://localhost:4646 --out /tmp/e2e
```

It never calls the model, and any request that would change data is answered with an empty success instead of reaching the server, so it is safe to point at real data. It writes screenshots and `report.json`, and lists the console errors, overflow, scrolling and click failures it found.

## License

[MIT](LICENSE) © Govind Mittal
