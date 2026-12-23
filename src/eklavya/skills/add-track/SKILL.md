---
name: add-track
description: "Add a new track (pillar) or new concepts to the learner's curriculum and priorities properly, from what they ask for, a job description, their résumé, or a test they took. Read it whenever the learner wants to learn something their plan doesn't cover yet, reorder their tracks, or turn a JD, résumé or test into a learning plan."
---

# Adding a track or concepts

The learner's plan lives in three places, all saved through `save_baseline`:
- **pillars** (tracks, e.g. "Shell, Bash & Linux"),
- **curriculum** (concepts inside a track, each with exact prerequisite names),
- **priorities** (each track's horizon now / next / later / paused, and its rank).

A track with no curriculum concepts is a trap: the tutor can only grade and schedule reviews for
concepts that are in the curriculum. Never add a track without its concepts.

## Steps

1. **See what exists.** Read-only queries run without asking:
   `sqlite3 -readonly eklavya.db "SELECT name FROM pillars"`
   `sqlite3 -readonly eklavya.db "SELECT concept, pillar FROM curriculum WHERE pillar LIKE '%Python%'"`
   `sqlite3 -readonly eklavya.db "SELECT p.name, pp.horizon, pp.rank FROM pillar_priorities pp JOIN pillars p ON p.id = pp.pillar_id ORDER BY pp.rank"`
   If a track or concept for the same idea already exists, extend it; never create a second one
   with a different name.
2. **Draft the concepts** for the whole path, not just the first step: usually 6 to 12 per track,
   each one teachable unit, in the order they are learnt. Prerequisites are EXACT concept names,
   pipe-separated (`"Pipes, redirection and exit codes|Environment variables, PATH and dotfiles"`),
   and may point to concepts in other tracks. No `[ ] "` characters in names.
3. **Show the learner the plan** in a few lines (track, horizon, the concept list) and adjust it
   with them. It is theirs to approve.
4. **Save in one call:**
   `save_baseline(pillars=[{"name": ..., "prereq_pillars": [...]}], curriculum=[{"concept": ..., "prereqs": ..., "pillar": ...}, ...], priorities=[{"pillar": ..., "horizon": "next", "rank": ...}])`
   For rank, read the current order first and place the track where they want it; ranks are
   positions in one list (Now first, then Next, Later).
5. **Check nothing was missed.** Query the curriculum for that track again and compare with your
   draft and with the source (the JD's requirements, the résumé's claims, the test's topics).
   Report anything missing and add it.
6. **Sources.** Offer to find a starter set of resources for the track (the `curate-resources`
   skill). Do not follow anything they did not agree to.

## From a job description, a résumé or a test

- **Job description:** list every skill and technology it names, mark which the learner already
  has (from their ratings, curriculum and profile), and turn the gaps into concepts in the right
  tracks. Prefer the broader topic the JD implies over one narrow tool.
- **Résumé:** every claim they may be asked to defend becomes practice (see `resume-claims`).
- **A test or assessment they share (screenshots, a PDF):** transcribe the questions, go through
  right and wrong answers with them, call `schedule_review(concept, what they got wrong,
  curriculum_concept=...)` for each miss, and add the broader topics behind the questions, not
  only the exact ones asked. Do not write the test's name or their score into their profile.

## Re-tagging their Path after a change

Path items carry `pillars` and `projects` (JSON lists) used to rank them. After a track is added
or renamed, offer to re-tag matching items. This writes to their data, so it needs their approval:
`sqlite3 eklavya.db "UPDATE path_items SET pillars = json_insert(pillars, '$[#]', 'New track') WHERE title LIKE '%keyword%' AND pillars NOT LIKE '%New track%'"`
Show them the matching titles first with a read-only SELECT, and drop the ones that do not fit.
