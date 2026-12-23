---
name: daily-plan
description: "Make a realistic, time-blocked plan for the learner's day from their priorities, due reviews, Path and projects, track it as they work, and carry unfinished blocks forward. Read it when the learner asks what to do today, wants a plan or routine, or says how much time they have."
---

# A plan for today

## Steps

1. **Time and energy.** Ask how many hours they have today (or use their saved `daily_hours`
   preference) and anything fixed (work, a call). Save a new standing answer with
   `remember_preference("daily_hours", ...)`.
2. **Read the state** (read-only, no approval needed):
   - today's focus and reviews: `suggest_focus(minutes)`;
   - priorities: `sqlite3 -readonly eklavya.db "SELECT p.name, pp.horizon FROM pillar_priorities pp JOIN pillars p ON p.id = pp.pillar_id ORDER BY pp.rank"`;
   - projects: `sqlite3 -readonly eklavya.db "SELECT name, horizon FROM projects WHERE horizon='now' ORDER BY rank"`;
   - their next Path items: `path_next` (when available in this mode);
   - yesterday's plan, if any: `/workspace/plans/<yesterday>.md`.
3. **Write** `/workspace/plans/<YYYY-MM-DD>.md` with blocks of 25 to 90 minutes:
   time | what (a concept, a Path item, a project step, reviews) | why (which goal it serves) |
   done when (an exit check: a drill passed, a function written, a page read and explained back).
   Lead with the hardest work when they are fresh. Reviews take at most about a third of the time.
   Carry over yesterday's unfinished blocks first, or drop them with them if they no longer matter.
   Leave slack: plan about 80% of the time.
4. **Show it** in chat as a short list, and say the file is in their workspace.
5. **Track it.** When a block's exit check is met in the session, tick it in the file
   (`- [x]`). At the end of the day or session, write one line per block: done, moved, or dropped.

A plan they will not follow is worse than none: keep it short and honest about the hours.
