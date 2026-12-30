# Ekalavya 🏹

**An agentic AI coding tutor that teaches you, tests you, and refuses to let your skills atrophy.**

> स्वाध्याय · साधना · सिद्धि — *self-study · devoted practice · mastery*

<p align="center">
  <a href="docs/screenshots/demo.mp4"><img src="docs/screenshots/demo.gif" width="94%" alt="From the film: the tutor finds a bug and asks the learner to predict the result, a payment agent charges one order twice, and Ekalavya's arrow hits the target"></a>
  <br><a href="docs/screenshots/demo.mp4"><b>Watch the film</b></a> (2 minutes 10 seconds, with sound). The app screens are the real app, on a demo account.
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
<td><code>eklavya mcp</code> (<a href="#drive-it-from-another-agent-mcp">setup</a>)<br>Claude Code, Cursor or any MCP client teaches; Ekalavya keeps the score</td>
</tr>
</table>

## Quick start

You need macOS or Linux (on Windows, use [WSL](https://learn.microsoft.com/windows/wsl/install)), git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and an API key from one model provider. uv fetches Python 3.12 if you don't have it. The install takes about 400 MB.

**1. Get the code**

```bash
git clone --depth 1 https://github.com/govinda610/ekalavya.git
cd ekalavya
uv sync
cp .env.example .env
```

On Linux, also install the sandbox that practice code runs in: `sudo apt install bubblewrap`. macOS has one built in. For online tests in other languages than Python, install what you want to use: a JDK (17 or later), g++, or Node.js (18 or later). `uv run eklavya doctor` shows what it found.

**2. Add one key.** Open `.env` and paste your key after the matching name:

| Provider | Name in `.env` | Where to get the key |
|---|---|---|
| Claude | `EKLAVYA_ANTHROPIC_API_KEY` | [platform.claude.com](https://platform.claude.com/settings/keys) |
| OpenAI | `EKLAVYA_OPENAI_API_KEY` | [platform.openai.com](https://platform.openai.com/api-keys) |
| GLM | `EKLAVYA_GLM_API_KEY` | [z.ai](https://z.ai/manage-apikey/apikey-list) |
| MiniMax | `EKLAVYA_MINIMAX_API_KEY` | [platform.minimax.io](https://platform.minimax.io) |
| Qwen | `EKLAVYA_QWEN_API_KEY` | [Alibaba Model Studio](https://www.alibabacloud.com/help/en/model-studio/get-api-key), **Token Plan** key only |
| Kimi | `EKLAVYA_KIMI_API_KEY` | [kimi.com](https://www.kimi.com/code), **coding plan** key only |

No key? If you already use Claude Code or Antigravity on this computer, Ekalavya can [teach with that login](#use-your-claude-code-or-antigravity-login) instead.

Optional: a [Tavily](https://app.tavily.com) key as `TAVILY_API_KEY` lets the tutor look up current job posts and interview questions.

**What it costs.** Ekalavya is free; the provider charges you for the model. A session of about ten messages used 0.6 to 1.4 million tokens in our tests, more than 90% of them cached. At list prices that is a few US cents on a small model such as Qwen Flash, and roughly $0.50 to $1.20 on Claude Opus, the default for a Claude key. You can pick a cheaper model under **Settings**.

**3. Check it, then start**

```bash
uv run eklavya doctor    # tries your key and says what is missing
uv run eklavya serve     # opens http://127.0.0.1:4646
```

The first visit is a short interview about your work and goals. Prefer the terminal? Run `uv run eklavya tui`.

**Update:** `git pull`, then `uv sync`. **Uninstall:** delete the `ekalavya` folder. Your learning record is in `~/.eklavya-data`; delete that too if you don't want it.

## Watch it catch a bug

In the video, the learner writes `first_unique(s)` and loops over `set(s)` to find the first character that appears once. It looks right, but a set has no order. The tutor doesn't fix it. It gives one input, asks the learner to predict the result, and asks which of the two loops knows what "first" means.

In another session on the same problem, it re-ran the fixed code under twelve different hash seeds before recording a pass, then wrote the lesson into the learner's library.

<table>
<tr>
<td width="50%"><a href="docs/screenshots/arena.jpg"><img src="docs/screenshots/arena.jpg" alt="The tutor says there is a bug in one line and asks the learner to predict what the code returns"></a><br><b>Questions before answers.</b> It says there is a bug, not where it is.</td>
<td width="50%"><a href="docs/screenshots/lesson.jpg"><img src="docs/screenshots/lesson.jpg" alt="The lesson the tutor wrote: order guarantees, dict versus set"></a><br><b>The lesson it leaves behind.</b> Opened in the Canvas and kept in your library.</td>
</tr>
</table>

## Practise on your own project

Interviewers go deepest on the projects you claim, and code written with AI is easy to ship and hard to explain. Press **Practise** beside a project in Your Path, choose its folder (or give a GitHub link), and pick one: explain how it works, find a bug planted in a copy of it, rebuild a part that was taken out, or defend it to an interviewer. Your own files are never changed, and keys, `.env` files and libraries are left out of the copy.

<table>
<tr>
<td width="50%"><a href="docs/screenshots/project-practise.jpg"><img src="docs/screenshots/project-practise.jpg" alt="Four ways to practise a project: explain it, find a planted bug, rebuild a part, defend it"></a><br><b>Four ways to be tested on it.</b> The questions come from your real code.</td>
<td width="50%"><a href="docs/screenshots/project-lab.jpg"><img src="docs/screenshots/project-lab.jpg" alt="A copy of the learner's price watcher open as a lab, with a planted bug to find"></a><br><b>A bug in your own code.</b> The tutor breaks one rule in a copy and writes the tests; you find it.</td>
</tr>
</table>

## Online tests: before anyone talks to you

Many companies start with a timed test on HackerRank, CodeSignal, Codility, HackerEarth, Mettl or a platform you have never seen. They differ in a few habits: whether you read input or fill in a function, what a submission tells you, whether a wrong choice costs points. Practise each habit, or enter what your own invitation says.

<table>
<tr>
<td width="50%"><a href="docs/screenshots/online-test.jpg"><img src="docs/screenshots/online-test.jpg" alt="A test in progress: the question on the left, the editor on the right, the clock, and which hidden cases passed"></a><br><b>The real conditions.</b> A clock, hidden cases, large inputs that catch slow code, and no tutor.</td>
<td width="50%"><a href="docs/screenshots/online-test-result.jpg"><img src="docs/screenshots/online-test-result.jpg" alt="A result: the score, what cost points, and each question with its cases and time"></a><br><b>Then the lesson.</b> What cost you points, one case that failed, a good solution, and Ekalavya goes through it with you. The topics return in your reviews.</td>
</tr>
</table>

Answer in Python, Java, C++ or JavaScript, chosen per question, and in SQL. There are 55 original problems and 54 multiple-choice questions on computer science and machine learning. New ones come first, then your weaker topics. In a terminal: `eklavya online-test`.

When they run low, Ekalavya writes more. A model can be wrong, so a new problem only counts after its hidden cases catch a typical mistake, a slow method fails on the harder ones, and a second model, which sees only the text, gets every case right.

## Labs: practise the round, not the puzzle

Labs are 45 small codebases of a few files each: find the bug, build the missing piece, solve an algorithm in stages, or finish a take-home. Most are modelled on interview rounds people have reported, and you can search them by firm, topic or kind.

<table>
<tr>
<td width="50%"><a href="docs/screenshots/labs.jpg"><img src="docs/screenshots/labs.jpg" alt="The list of labs with search, filters by kind, and a firm picker"></a><br><b>Pick one, or ask for one.</b> The tutor can also write a lab on what you want to practise.</td>
<td width="50%"><a href="docs/screenshots/lab-tests.jpg"><img src="docs/screenshots/lab-tests.jpg" alt="A lab open in the editor: the file tree, the code, and nine passing tests"></a><br><b>A real project.</b> Files, a command line, and tests you can run as often as you like. Submitting also runs hidden checks.</td>
</tr>
</table>

A timed round starts a clock and limits what the tutor can see, as in a real interview. In a terminal, `eklavya labs` does the same with your own editor.

## Feed and Your Path: learn from what you already follow

Follow YouTube channels and playlists, blogs, subreddits, X accounts and paper topics. Ekalavya reads what is new each day, places it on your skill map, and ranks it by what you are working on now.

<table>
<tr>
<td width="50%"><a href="docs/screenshots/feed.jpg"><img src="docs/screenshots/feed.jpg" alt="A Feed card made from a video, with Test me, Save, Not for me and Open"></a><br><b>Feed.</b> One idea per card, and one question to prove you got it. A right answer counts on your map.</td>
<td width="50%"><a href="docs/screenshots/path.jpg"><img src="docs/screenshots/path.jpg" alt="Your Path: ranked items with search and three ways to order them"></a><br><b>Your Path.</b> Everything you follow, in the order worth reading, with a search box.</td>
</tr>
<tr>
<td width="50%"><a href="docs/screenshots/learned.jpg"><img src="docs/screenshots/learned.jpg" alt="A note on an article: what the learner took from it, what they got right, and what was also worth taking"></a><br><b>What you've learned from.</b> Say what you took from a video or article; it checks that against what was actually said.</td>
<td width="50%"><a href="docs/screenshots/learned-test.jpg"><img src="docs/screenshots/learned-test.jpg" alt="Questions written from the article, with a confidence choice for each"></a><br><b>Then it tests you.</b> The questions come from that video or article.</td>
</tr>
</table>

**What you've learned from.** Say what you already watched or read, what you took from it and what lost you. Ekalavya reads the real transcript or paper, tells you what you missed or misread, and writes a short test. Whatever was unclear goes into your reviews and changes what comes next. Follow a YouTube playlist as a course and its lectures stay in order, with the tutor able to look up what each one said.

New items arrive once a day while the app is open. Blogs work out of the box. The other sources need the `ws` command from [web-search-mcp](https://github.com/govinda610/web-search-mcp).

## Open source: fix something real

Practice only goes so far, so Ekalavya also finds you real work. It matches 67 well-known projects (vLLM, PEFT, scikit-learn, TransformerLens, NetworkX, pytest and more) to your topics and goals, and looks each week for issues that nobody has taken yet, with what you would learn and whether you need a GPU.

Then it guides you through one: understand it, see it fail, write a failing test, fix it, prepare the pull request. It reads the project's real code with you and gives hints; you write the fix and send it yourself. Nothing is ever posted for you. Once GitHub says your pull request was merged, it counts on your Forest Map and can go on a public page you turn on.

<p align="center">
  <a href="docs/screenshots/open-source.jpg"><img src="docs/screenshots/open-source.jpg" width="80%" alt="Two suggested issues, each with why it fits, what you would learn, its size and whether it needs a GPU"></a>
</p>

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
- ⚖️ **Multi-provider with failover** — Claude, OpenAI, GLM, MiniMax, Qwen and Kimi. Set several keys and a session auto-fails-over if one is down.
- 🎮 **Game modes** — mock interviews, simulated company take-homes reviewed like the real thing, an "AI-allowed" interview (the assistant is deliberately imperfect — you're scored on how well you *use and verify* it), plus Rapid recall, the Gauntlet and the Trial of mastery.
- 🧭 **Vision, goals and priorities** — you say where you want to end up (a *vision* with no deadline) and your long, medium and short goals. Tracks are set to Now, Next, Later or Paused, each with its reason, and practice draws from what is Now. A warning shows when a track sits ahead of its prerequisite, unless its reason already explains why.
- 📚 **Artifacts library** (the Scriptorium) — durable lessons, code, HTML, and visuals the tutor authors, grouped by pillar and kept for you.
- 📄 **Notes on your PDFs** — open a book or paper from the Library, read it beside a notes panel, and keep notes page by page. They are saved as plain markdown in your workspace, and the tutor reads them, so a question you wrote on page 40 can become tomorrow's drill.
- 👥 **Multi-user with per-user isolation** — each account gets its own SQLite home; a user's workspace can never read another's data or the account table.
- 🏆 **Opt-in leaderboard with the Eklavya Score** — a privacy-safe board (public handle only, never email/name) ranking opted-in learners by a transparent composite: 40% unassisted skill · 20% mastery · 20% XP · 10% streak · 10% achievements.

## A look around

Every screen below is a made-up learner, "Arjun".

<table>
<tr>
<td width="50%"><a href="docs/screenshots/chooser.jpg"><img src="docs/screenshots/chooser.jpg" alt="The chooser: your Now groves, ten modes and Labs"></a><br><b>What shall we work on?</b> Ten modes and Labs, or let Ekalavya pick your weakest spot.</td>
<td width="50%"><a href="docs/screenshots/forest.jpg"><img src="docs/screenshots/forest.jpg" alt="The Forest of Mastery"></a><br><b>The Forest of Mastery.</b> Every topic by stage, what it needs first, what is learned, and where you are.</td>
</tr>
<tr>
<td width="50%"><a href="docs/screenshots/getting-better.jpg"><img src="docs/screenshots/getting-better.jpg" alt="Am I actually getting better: ability score, score on your own over time, and the gap with AI help"></a><br><b>Am I actually getting better?</b> A fixed test the tutor never teaches from, and your score with and without AI help.</td>
<td width="50%"><a href="docs/screenshots/maths.jpg"><img src="docs/screenshots/maths.jpg" alt="A probability answer checked two ways, with the maths typeset"></a><br><b>Maths, checked.</b> It verified this answer two ways, then asked for the step the learner skipped.</td>
</tr>
<tr>
<td width="50%"><a href="docs/screenshots/scene-3d.jpg"><img src="docs/screenshots/scene-3d.jpg" alt="A 3D loss surface drawn in chat, with gradient descent at learning rate 0.05"></a><br><b>Explainers you can turn.</b> Ask for an idea drawn: drag to orbit, step through it, move its sliders.</td>
<td width="50%"><a href="docs/screenshots/scene-3d-lr.jpg"><img src="docs/screenshots/scene-3d-lr.jpg" alt="The same scene at learning rate 0.4: the path zig-zags across the valley"></a><br><b>Change it, see it.</b> The same scene at learning rate 0.4 overshoots the valley.</td>
</tr>
<tr>
<td width="50%"><a href="docs/screenshots/mock-interview.jpg"><img src="docs/screenshots/mock-interview.jpg" alt="A mock interview: the rounds, their timing, and what is scored"></a><br><b>Mock interview.</b> A final-round loop built from your goals, with timings and what each round scores.</td>
<td width="50%"><a href="docs/screenshots/priorities.jpg"><img src="docs/screenshots/priorities.jpg" alt="Priorities: vision, goals, and Now, Next, Later and Paused topics"></a><br><b>Priorities.</b> Worked back from your vision, each with its reason.</td>
</tr>
<tr>
<td width="50%"><a href="docs/screenshots/canvas.jpg"><img src="docs/screenshots/canvas.jpg" alt="A step-through visualiser in the Canvas beside the chat"></a><br><b>The Canvas.</b> Step-through visualisers the tutor writes, kept in your library.</td>
<td width="50%"><a href="docs/screenshots/pdf-notes.jpg"><img src="docs/screenshots/pdf-notes.jpg" alt="Reading a PDF with page notes beside it"></a><br><b>Notes on your PDFs.</b> Keep notes page by page; the tutor reads them too.</td>
</tr>
</table>

<details>
<summary><b>More screens</b>: overview, profile, library, settings, diagrams, first visit, cheat penalty</summary>
<br>
<table>
<tr>
<td width="50%"><a href="docs/screenshots/overview.jpg"><img src="docs/screenshots/overview.jpg" alt="Overview: level, streak, ability on your own, today's quest and goals"></a><br><b>Overview.</b> Your level, your ability without AI help, and what to do next.</td>
<td width="50%"><a href="docs/screenshots/profile.jpg"><img src="docs/screenshots/profile.jpg" alt="Profile and goals, editable"></a><br><b>Profile.</b> What Ekalavya knows about you. You can edit all of it.</td>
</tr>
<tr>
<td width="50%"><a href="docs/screenshots/library.jpg"><img src="docs/screenshots/library.jpg" alt="Library: documents and lessons by topic"></a><br><b>Library.</b> Your PDFs, and everything the tutor wrote for you.</td>
<td width="50%"><a href="docs/screenshots/settings.jpg"><img src="docs/screenshots/settings.jpg" alt="Settings: cheat penalty, guru voice, provider and model"></a><br><b>Settings.</b> Cheat penalty, guru voice, provider and model.</td>
</tr>
<tr>
<td width="50%"><a href="docs/screenshots/diagram.jpg"><img src="docs/screenshots/diagram.jpg" alt="A flowchart of a Python dict lookup, drawn in chat"></a><br><b>Diagrams in chat.</b> Flowcharts, sequence and state diagrams, inline.</td>
<td width="50%"><a href="docs/screenshots/onboarding.jpg"><img src="docs/screenshots/onboarding.jpg" alt="Onboarding a new learner"></a><br><b>First visit.</b> An interview about your work and goals; a résumé is optional.</td>
</tr>
<tr>
<td width="50%"><a href="docs/screenshots/anti-cheat.jpg"><img src="docs/screenshots/anti-cheat.jpg" alt="The penalty for a pasted answer"></a><br><b>Cheat penalty.</b> Paste a full solution and the round is lost. It can be switched off.</td>
</tr>
</table>
</details>

<details>
<summary><b>On a phone</b></summary>
<br>
<table>
<tr>
<td width="25%"><img src="docs/screenshots/phone-chooser.jpg" alt="The chooser on a phone"></td>
<td width="25%"><img src="docs/screenshots/phone-arena.jpg" alt="The tutor's reply on a phone"></td>
<td width="25%"><img src="docs/screenshots/phone-feed.jpg" alt="The Feed on a phone"></td>
<td width="25%"><img src="docs/screenshots/phone-learned.jpg" alt="A note on an article on a phone"></td>
</tr>
<tr>
<td width="25%"><img src="docs/screenshots/phone-open-source.jpg" alt="Open-source issues on a phone"></td>
<td width="25%"><img src="docs/screenshots/phone-forest.jpg" alt="The forest map on a phone"></td>
<td width="25%"><img src="docs/screenshots/phone-overview.jpg" alt="Your progress on a phone"></td>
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

## Commands

Run each one from the `ekalavya` folder with `uv run` in front.

| Command | What it does |
|---|---|
| `uv run eklavya` | Just run it — onboards you on first run, else drops into practice |
| `uv run eklavya serve` | The full web app (practice, editor, forest map, progress) — no terminal needed |
| `uv run eklavya tui` | The immersive terminal UI, with a built-in code editor |
| `uv run eklavya onboard` | One-time Socratic interview → your baseline mastery map |
| `uv run eklavya practice --minutes N` | A plain-CLI practice session |
| `uv run eklavya mock --minutes N` | A mock technical interview with an honest scorecard |
| `uv run eklavya takehome --minutes N` | A simulated company take-home, reviewed like the real thing |
| `uv run eklavya labs` | Multi-file labs in your own editor: `list`, `open`, `test`, `submit`, `reset` |
| `uv run eklavya online-test` | A timed test as companies send them: `list`, `start`, `show`, `run`, `submit`, `finish`, `result`, and `write` for new questions; `--language java` |
| `uv run eklavya collect` | Refresh what you follow (run daily by a timer on a server) |
| `uv run eklavya assess` | An AI-off sitting on the frozen benchmark → your ability score θ |
| `uv run eklavya scan PATH` | Tailor your pillars to a repo you work on (asks first) |
| `uv run eklavya mcp` | Run as an MCP server so another agent can drive your practice |
| `uv run eklavya doctor` | Check Python, the sandbox, your model key and your data |

Inside any terminal session, type `/` for commands (`/help`, `/stats`, `/goals`, `/priorities`, `/chats`, `/exit`); prefixes work, like the agents you already use. When the tutor reads your own state (for example looking up a curriculum concept with a read-only `sqlite3` query) it runs without asking, as in the browser; anything else asks first.

With several accounts on one machine, pick one with `eklavya --user you@example.com …` or `eklavya login`; `eklavya whoami` shows which account and data folder a command uses.

### Providers

GLM, MiniMax, Qwen and Kimi speak the Anthropic API, so the Claude client handles them with a different base URL and token. OpenAI uses its Responses API.

| Provider | Env var | Default model |
|---|---|---|
| GLM (z.ai) | `EKLAVYA_GLM_API_KEY` | `glm-5.2` |
| MiniMax | `EKLAVYA_MINIMAX_API_KEY` | `MiniMax-M3` |
| Qwen (Alibaba) | `EKLAVYA_QWEN_API_KEY` | `qwen3.8-flash` |
| Kimi (Moonshot) | `EKLAVYA_KIMI_API_KEY` | `k3` |
| Claude (Anthropic) | `EKLAVYA_ANTHROPIC_API_KEY` | `claude-opus-5-6` |
| OpenAI | `EKLAVYA_OPENAI_API_KEY` | `gpt-6.2-sol` |

Claude and OpenAI read only the `EKLAVYA_`-prefixed key, so an `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` you exported for other tools is never picked up and billed by surprise.

Set **one** and it just works. Set **several** and a session automatically fails over to the next configured provider if one is down or rate-limited.

### Use your Claude Code or Antigravity login

If you run Ekalavya on your own computer and already use [Claude Code](https://code.claude.com/docs) or [Antigravity](https://antigravity.google) there, it can teach with that login instead of an API key. It uses your plan's own limits.

1. Sign in once in a terminal, with `claude` or `agy`.
2. In Ekalavya, open **Settings** and choose **Claude Code (your login)** or **Antigravity (your login)** as the provider, then a model. A small one, such as Haiku or Gemini Flash, uses less of your plan.

Or set it before starting, which also works for the terminal app:

```bash
EKLAVYA_PROVIDER=claude-code uv run eklavya serve    # or antigravity
```

`uv run eklavya doctor` shows whether each program is installed and signed in, without using any of your plan.

- **Only if you choose it.** It never joins the failover list by itself. If you have also set API keys, those providers are still used in two cases, and charge as usual: when the login fails, and to check the tutor's answers and grades with a second model. Remove the keys if you want only the login.
- **Only Ekalavya's tools.** Ekalavya starts the program in an empty temporary folder with its own shell, file and browser tools off, and without your MCP servers, hooks, memory or project settings.
- **Your login stays where it is.** The program signs in by itself; Ekalavya never reads its login. Keys such as `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` are hidden from it, so they are not billed by accident.
- **Your own computer only.** It is switched off when `EKLAVYA_DEPLOYED=1`.
- **A short wait first.** In our tests the first words came after 5 to 16 seconds.
- **Antigravity limits.** It gives up on a tool after 3 minutes and shortens long tool results. When that is about to happen, Ekalavya starts it again with the conversation so far, which costs extra time and tokens.

### Drive it from another agent (MCP)

Ekalavya can run as an [MCP](https://modelcontextprotocol.io) server. Point a coding agent at it and *that* agent becomes the teacher, while Ekalavya keeps the real state: your profile, goals, priorities, ratings, reviews and graded attempts. Agents that connect get short teaching instructions (Socratic, confidence first, every answer through a grader), and a `practice_session` prompt with the full method.

| Tool | What it does |
|---|---|
| `session_brief` | Call first: profile, vision and goals, priorities, saved preferences, time since the last session, reviews due |
| `suggest_focus` · `get_progress` · `get_priorities` · `list_goals` · `get_curriculum` | What to work on and where you stand |
| `grade_and_record` | Grade a code drill in the sandbox against the agent's own tests and reference, and record it |
| `grade` | Grade any answer: code, numeric, symbolic, choice, or a written answer against a rubric |
| `record_attempt` · `schedule_review` | Record a self-assessed answer; schedule a gap for spaced review |
| `log_learned` · `answer_learned` · `read_source` | Note something they watched or read, test them on it, and look up what it really says |
| `open_source` · `read_code` | Guide them through fixing a real issue, reading the project's current code |
| `list_projects` · `save_projects` · `read_code` | Practise on their own project: bring its code in, then quiz it, or make them defend it |
| `add_goal` · `get_questions` · `web_search` | Save a goal; real interview questions; live web search |

For Claude Code, available in every project:

```bash
claude mcp add -s user ekalavya -e EKLAVYA_USER=you@example.com -- /path/to/ekalavya/.venv/bin/eklavya mcp
```

or in an `.mcp.json`:

```json
{ "mcpServers": { "ekalavya": { "command": "/path/to/ekalavya/.venv/bin/eklavya", "args": ["mcp"],
                                "env": { "EKLAVYA_USER": "you@example.com" } } } }
```

For [Pi](https://pi.dev):

```bash
pi mcp add ekalavya --env EKLAVYA_USER=you@example.com -- /path/to/ekalavya/.venv/bin/eklavya mcp
```

For Antigravity:

```bash
agy mcp add -e EKLAVYA_USER=you@example.com ekalavya -- /path/to/ekalavya/.venv/bin/eklavya mcp
```

When Antigravity runs without a screen (`agy -p`), nobody can approve a tool, so allow Ekalavya's tools for that run:

```bash
agy --settings '{"permissions":{"allow":["mcp(ekalavya/*)"]}}' -p "Start my Ekalavya practice"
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
| `claude-code`, `antigravity` | none: [your own login](#use-your-claude-code-or-antigravity-login), only when chosen |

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

Every variable is optional except a provider key, or `EKLAVYA_PROVIDER` when you use your Claude Code or Antigravity login. Full annotated list in [`.env.example`](.env.example).

| Variable | Purpose | Default |
|---|---|---|
| `EKLAVYA_GLM_API_KEY` / `EKLAVYA_MINIMAX_API_KEY` / `EKLAVYA_QWEN_API_KEY` / `EKLAVYA_KIMI_API_KEY` / `EKLAVYA_ANTHROPIC_API_KEY` / `EKLAVYA_OPENAI_API_KEY` | Provider credentials (set ≥1) | — |
| `EKLAVYA_PROVIDER` | Default provider to teach with | `glm` |
| `EKLAVYA_PROVIDERS` | Path to a custom `providers.json` | `<data root>/providers.json` |
| `TAVILY_API_KEY` / `SERPER_API_KEY` | Web search for fresh interview questions | off |
| `GITHUB_TOKEN` | Read more of GitHub per hour when finding issues (public pages only) | off |
| `EKLAVYA_VERIFY` | Self-check hallucination judge | on |
| `EKLAVYA_DATA_ROOT` | Where all state lives (parent of `users/`) | `~/.eklavya-data` |
| `EKLAVYA_DEPLOYED` | Hosted posture: full auth + isolation | off |
| `EKLAVYA_SECRET_KEY` | Signs session cookies (**required** when deployed) | — |
| `EKLAVYA_SIGNUP_APPROVAL` | New signups need owner approval | off |
| `EKLAVYA_DAILY_TURNS` | Hosted: messages one account can send in a day | 200 |
| `EKLAVYA_SANDBOX_JAIL` | `off` runs practice code without the sandbox, so it can read your files | `auto` |
| `EKLAVYA_TRUST_PROXY` | Trust `X-Forwarded-For` (behind a trusted proxy only) | off |

## Tech stack

FastAPI / Starlette · [LangGraph](https://github.com/langchain-ai/langgraph) + [deepagents](https://github.com/langchain-ai/deepagents) · LangChain (Anthropic-compatible clients) · SQLite (per-user) · [FSRS](https://github.com/open-spaced-repetition) spaced repetition · SymPy graders · Textual (TUI) · Typer + Rich (CLI) · argon2 password hashing · vanilla-JS SPA (Chart.js, KaTeX, marked, DOMPurify).

## Why it works — the science

Ekalavya isn't just gamified drills; every design choice traces to the learning-science literature. The core bet is counterintuitive but well established: **AI that hands you answers quietly erodes real skill, while AI that forces you to retrieve and reason builds it.**

- **Giving answers hurts durable learning.** In a randomized field experiment (~1,000 students), an unrestricted GPT-4 tutor raised *assisted* practice performance by ~48% but dropped *unaided* exam scores by **~17%** vs. controls — while a *safeguarded* tutor that gives hints instead of answers kept the gains **without** the harm ([Bastani et al., 2024](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4895486)). That safeguarded design is exactly what Ekalavya is (and why it penalises pasted code).
- **A well-designed tutor beats even great teaching.** A Harvard RCT (N=194) found a Socratic, scaffolded AI tutor made students learn **significantly more in less time** than an active-learning classroom — and feel more engaged ([Kestin et al., *Scientific Reports* 2025](https://www.nature.com/articles/s41598-025-97652-6)).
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

## Security and contributing

Found a security problem? See [SECURITY.md](SECURITY.md). Bugs and ideas are welcome as [issues](https://github.com/govinda610/ekalavya/issues); [CONTRIBUTING.md](CONTRIBUTING.md) says how to send a change.

## License

[MIT](LICENSE) © Govind Mittal
