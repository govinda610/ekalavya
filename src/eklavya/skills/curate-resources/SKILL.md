---
name: curate-resources
description: "Find and add the best current resources for a topic or track to the learner's Path, in a sensible order (start here, then deeper, then reference), as single links or followed sources. Read it when the learner asks what to read or watch for something, wants a starter list for a new field, or wants a series in order."
---

# Curating resources

## What good looks like

- 5 to 8 resources, not 30. Each one earns its place: say in one line what it teaches and why it
  beats the alternatives.
- Ordered by what must come first (prerequisites, then the core, then depth, then reference).
  Hands-on and implementation-heavy first when the learner learns by building.
- Current: check the date. Prefer the latest edition; drop material a newer source has replaced,
  unless it is the landmark original (then say so).
- First-hand and in depth: the author's own post, the course, the paper, the repository. Avoid
  SEO summaries and AI-written listicles.
- Fits THIS learner: their Now and Next tracks, their projects, what they already know (do not
  add a beginner series on something they use daily).

## Steps

1. Read their priorities and projects first (read-only):
   `sqlite3 -readonly eklavya.db "SELECT p.name, pp.horizon FROM pillar_priorities pp JOIN pillars p ON p.id = pp.pillar_id ORDER BY pp.rank"`
   `sqlite3 -readonly eklavya.db "SELECT name, horizon, why FROM projects WHERE horizon IN ('now','next')"`
   and what is already in their Path for the topic:
   `sqlite3 -readonly eklavya.db "SELECT title, url, status FROM path_items WHERE title LIKE '%topic%'"`
2. Search with `web_search` (several focused queries; read the best pages). Note dates.
3. Show the learner the short list with the one-line reasons and the order. Adjust with them.
4. Add only what they accept:
   - a single page, repo, article or video: `follow_source("link", url, "Clear title: what it teaches")`
   - a channel, playlist, newsletter, feed or paper topic they want new items from:
     `follow_source(kind, ref, label)` (see its description for kinds).
5. Tell them where it went ("in Your Path") and which one to start with.

A source they did not ask for is noise: when unsure, propose, do not follow.
