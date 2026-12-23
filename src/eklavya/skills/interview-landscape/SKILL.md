---
name: interview-landscape
description: "Research how interviews actually run for a target role across the companies the learner is aiming at (rounds, formats, take-homes, debugging rounds, example questions, what candidates report), and turn it into their plan. Read it when the learner names a role or a set of companies, asks \"what will they ask\", or starts preparing for a kind of job rather than one specific opening."
---

# Interview landscape for a role

One campaign covers one company and one opening. This is the wider map: how the role is
interviewed across the firms the learner cares about, so their plan practises what is really
asked.

## Steps

1. **Pin the target.** Role (e.g. forward-deployed engineer, ML engineer, AI engineer, applied
   scientist), level, the companies or kinds of company (frontier labs, big tech, startups, remote
   US startups, freelancing platforms), and the date. Ask if unclear.
2. **Search, newest first** with `web_search` (several narrow queries per company: "<company>
   <role> interview process 2026", "<company> <role> take-home", "<role> debugging round",
   candidate write-ups on Reddit, Blind, personal blogs, LinkedIn posts, Glassdoor). Prefer
   first-hand candidate accounts and official career pages; note each source's date. Treat
   vendor "question bundles" as marketing unless candidates confirm them.
3. **Write the landscape** to `/workspace/campaigns/_landscape-<role>.md`:
   - per company: rounds in order, format of each (live coding, DSA level, ML from scratch,
     debugging a codebase, take-home and its size, system design, behavioural), time limits,
     languages and tools allowed, AI use allowed or not;
   - example tasks candidates reported, quoted with source and date;
   - what is common across companies, and what is rare;
   - sources, with dates.
4. **Turn it into the plan** with the learner:
   - the round types that matter most get priority (use the `add-track` skill for missing
     tracks and concepts; adjust Now / Next with their agreement);
   - representative tasks become practice: DSA problems at the reported level, debugging labs,
     take-home style exercises, mock rounds in the matching mode.
5. **Keep it alive:** when they start a campaign for one of these companies, read this file
   first; update it when they come back from a real interview (what was asked is the best
   evidence there is).
