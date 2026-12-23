---
name: skill-demand
description: "Measure market demand for skills from real job postings for the learner's target roles (how often each skill appears, at what pay, how hard it is to automate), compare it with their résumé and curriculum, and propose priority changes. Read it when the learner asks what is in demand, what to learn next for the market, or whether their plan matches the jobs they want."
---

# Skill demand

## Steps

1. **Targets.** Roles, seniority, locations or remote, and the kind of company. Read their goals
   and priorities first (read-only sqlite3 on `goals` and `pillar_priorities`).
2. **Collect postings.** About 15 to 25 recent postings per role with `web_search` (company
   career pages, job boards, recent dates only). Keep the URL and date of each. Note pay where a
   posting states it; never invent a salary.
3. **Count.** Normalise skill names (PyTorch = pytorch; "LLM fine-tuning" covers LoRA mentions
   only if the posting says so), then count in how many postings each skill appears.
4. **Compare.** For each skill: share of postings, stated pay range if any, whether it is on their
   résumé, whether it is in their curriculum, and how hard it is to automate away (judgement,
   say why in a few words).
5. **Write** `/workspace/market/<role>-<YYYY-MM-DD>.md`: the table, the sources, and three to
   five conclusions in plain words ("X appears in 70% of postings and is not in your plan").
6. **Propose, do not impose.** Suggest priority changes; apply them only when the learner agrees
   (the `add-track` skill for anything new). Market demand is one input; their own goals and the
   foundations a skill needs still come first.

Keep web use proportionate: one batch of searches per role, not an open-ended crawl.
