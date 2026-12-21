# The Path and the Feed

**Goal.** Ekalavya already knows what a learner *knows* (the Forest). It should also know what
they should *consume and do next*, drawn from the sources they actually follow (YouTube playlists
and channels, papers, Reddit, X, Instagram, Substack, courses, local paper folders) and from the
projects they actually work on, refreshed every day without anyone pasting links. The front of
it is a swipeable feed that is as pleasant to scroll as Instagram or TikTok, but ranked by what
will help, and where scrolling turns into proven learning.

## One system, three views

| View | Question it answers | Built from |
|---|---|---|
| **Forest** (exists) | What do I know? | pillars, ratings, attempts, cards |
| **Path** (new) | What do I do next, in what order? | sources → items, projects, Forest gaps |
| **Feed** (new) | What do I look at right now? | the top of the Path, plus reviews and checks |

Nothing is duplicated. Every item is tagged to Forest pillars. Watching or reading an item does
**not** grow the Forest; answering its quick check does (an ordinary `attempts` row on that pillar,
so ratings, cards and groves update the way they already do). "We read it and prove it."

## Learning mode (per learner)

- **need**: rank by what the learner's projects need now and where the Forest is weak; the rest
  of the backlog stays searchable but out of the way. Govind's mode (2,079 saved videos).
- **course**: work through sources and series in order (a beginner following a course).
- **mixed** (default): need first, but keep series moving.

## Data (created on first use, additive, per learner)

- `sources`: kind (youtube_playlist, youtube_channel, reddit, x, instagram, substack, rss,
  papers_trending, arxiv_query, local_folder, course), ref, label, flagged, added_by
  (learner|tutor|import), active, last_checked, last_error.
- `path_items`: source_id, kind (video, paper, post, chapter, course_unit), external_id (unique per
  source kind), title, url, author, published, minutes, series + position, pillars (json),
  projects (json), card (json: hook, key idea, quick check, clip start/end), status
  (new, queued, seen, proved, skipped), classified_at, created_at.
- `projects`: name, path, rank, why, goal, horizon (now/next/later/paused), last_active,
  sessions_30d, needs (json pillars), updated_at.

Secrets stay out of `settings.json` (which the browser can read): a learner's web-search token
goes in a separate file in their home, mode 600.

## How sources refresh every day

1. **Server collector** (`eklavya collect`, hourly timer like reminders, each learner once a
   day): for every active source, ask Govind's web-search MCP (`search.govindslife.duckdns.org`,
   the learner's own profile token, so each person's logins are their own) for what is new, using
   only the subset that matters: `social_fetch` (YouTube playlists and channels, Reddit, X,
   Instagram), `knowledge_search` (Hugging Face papers, Hacker News, Substack), `paper_search`,
   `fetch_page` (RSS), and `watch` for change detection where it fits. New entries become
   `path_items`; known ones are skipped by `external_id`.
2. **Local collector** (`eklavya sync-local`, runs on the learner's own computer): the paper
   folders (`~/Documents/Papers`, Syncthing `Docs to be Synced`) and a project scan across every
   coding agent (Pi, Codex, Antigravity, opencode, Gemini CLI, Claude Code). It shows what it
   will send and sends it only when approved; after the first approval it can run daily.
3. **Classifier**: each new item is classified exactly once (cursor: `classified_at`), in batches,
   by a cheap model: which pillars and projects it serves, minutes, a card (hook, one key idea,
   one quick-check question with its answer, the clip range for long videos when a transcript has
   timestamps). The call count is stated before any backfill.
4. **Tutor**: can add a source or an item itself (no approval step: "the teacher decides"), and
   can still take a pasted link.

## Ranking (the Path order)

score = project need (project rank × the item's fit to the project's needed pillars)
      + Forest gap (low rating on the item's pillars)
      + series continuity (next unwatched part of something started)
      + flagged-source bonus (3Blue1Brown, Karpathy, Welch Labs, Zachary Huang, Jia-Bin Huang,
        Julia Turc, Neural Breakdown with AVB)
      + freshness (feed items decay, backlog items don't)
      − already proved / skipped / known pillars.
Mode weights: need → project and gap dominate; course → series dominates.

## The Feed

Vertical, full-height cards, swipe to the next one. Card kinds: video clip (YouTube embed at the
key moment), paper idea, post distilled, review due, quick check (one tap), "go build" (opens the
editor on the project task), and a closing "done for today" card. Every few cards is a check.
After about 15 minutes it says so and shows what was learned. Further scrolling is reviews and
practice, not new novelty. Actions per card: Test me, Save to Path, Not for me (teaches the
ranking), Open the source. Skill chips on each card link to the Forest; a Forest grove lists its
sources.

## Emails

Two more kinds in the one reminder email, each with its own switch: **Next on your Path** and a
weekly **Field digest** (your best cards this week, plus what moved in the field).

## Phases (each shippable and tested on its own)

1. **Data + import**: tables, `learning_mode` setting, sources and projects APIs; import Govind's
   deduped YouTube library (2,079 videos) and the project scan with his priority order and reasons.
   Live import only after he approves the preview.
2. **Classifier + cards**: batched, cursor-based, stated call count.
3. **Feed UI + proof → Forest**: mobile first; checked with recorded frames, not one still.
4. **Path view + ranking + Forest links**.
5. **Daily collectors**: server (`eklavya collect` via the web-search MCP) and local (`sync-local`
   + project scan), plus the two new email kinds.
6. **Tutor and MCP tools**: add source, add item, next on path, list projects.

Every phase is tested on web, terminal and MCP where it applies, on a throwaway data root.
