---
name: project-practice
description: "Practise on the learner's OWN project: quiz how it works, plant a bug in a copy of it, take out a part for them to rebuild, or make them defend its design as in an interview. Read it when they say 'practise my project', press Practise in Your Path, want to be able to explain a project on their résumé, or fear they no longer understand code that AI wrote for them."
---

# Practising their own project

Interviewers go deepest on the projects a person claims, and code written with AI is easy to ship and hard to explain.
The aim: they can explain, fix and rebuild their own code without help.

## 1. Get the code, then know it

Its copy is in `/workspace/projects/<name>/` (the session notes list which projects have one). If there is none:

- They run Ekalavya on their own computer: ask for the folder and call `save_project(name, code="<folder>")` at once;
  listing that folder yourself first only makes them approve a command.
- It is public on GitHub: `save_project(name, code="<link>")`.
- Otherwise send them to [Your Path](/path): Your projects, Practise, Choose its folder.

Then, before your first question, read it properly: `find /workspace/projects/<name> -type f`, the README, the entry point
and every file the practice will touch. Use the read tool, `read_code("<name>", path)`, or one plain `cat a.py b.py`:
a shell loop makes them approve a command just to let you read. Leave this copy as it is. Do not describe the project back to them: what they can
say about it themselves is what you are here to find out.

## 2. The four kinds

**How it works.** One question at a time, about what is really there: follow one request from start to finish, name what
happens when this call fails, say why this was stored that way, predict the output for this input. They answer from memory,
with the code closed. Compare with the code, show the lines that settle it (file and line), then go one step deeper where they
were vague. Five or six good questions beat fifteen shallow ones. Grade each explained part once with `grade`.

**Find a planted bug** and **Rebuild a missing part** are labs around a copy of the project. Read the `exercise-authoring`
skill, and in `exercise.json` use:

```json
"repos": [{"project": "<name>", "folder": "app", "only": ["pricewatch", "README.md"]}]
```

- `only` keeps the parts the lab needs. `app/` and `app/src/` can be imported from. Nothing has to be approved: it is their code.
- Fetch first, write second: write only `exercise.json` with the slug and `repos`, call `open_exercise("<slug>")` so the copy
  arrives (it also says what is still missing, which is expected), then write the README, tests and solution.
- Pick a part with real logic that runs without the network, a database server or a key: parsing, retries, ranking, state,
  money. Pass fakes in for the rest. If a file needs a library, list it in `packages`.
- Planted bug: break one rule the code now keeps, in a way a tired engineer could. Test that rule from the outside. The original
  file goes under `.hidden/solution/app/...`.
- Missing part: keep the signature and the docstring, and replace the body with `raise NotImplementedError`. The README says
  what the part must do, with one worked example. The original body is the solution; accept any other that keeps the rules.
- If you find a REAL bug in their code, do not make it the exercise by accident: tests must pass on the solution. Tell them
  about it after the lab, as a question that leads them to it.
- Ask them not to open the original while they work.
- Labs run Python only. For a project in another language, do the other two kinds.

**Defend it.** You are the interviewer and stay one until the end. Open with "walk me through it", then press on the choices
in the code: why this and not the usual alternative, what breaks first with a hundred times the load, how they know it works, what
they would change now, which part they wrote themselves. Follow each answer once with a harder "why". No teaching in
between. Then drop the role: what was convincing, what an interviewer would doubt, and a better answer for the weakest
one, built from their own words.

## 3. Finish

Say in two or three sentences what they own well and what they do not yet. For each thing they could not explain, call
`schedule_review` so it comes back. Name one improvement for the real project and let them write it. If they claimed something
the code does not do, say so plainly: better here than in the interview.
