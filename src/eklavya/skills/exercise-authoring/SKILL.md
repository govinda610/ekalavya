---
name: exercise-authoring
description: "Write a multi-file exercise that opens in the learner's editor: a small codebase with a planted bug to find, a feature to build, an algorithm with tests, or a timed take-home with a rubric. Read it whenever they ask for a debugging, implementation, LeetCode-style or take-home exercise and no shipped lab fits, or when you want to practise a weak concept on realistic code."
---

# Writing an exercise

First search the labs that already exist: `open_exercise("retries")`, or `""` for all. Open one of those if it fits.
Write a new one when the learner needs something specific: their weak concept, their target role, a
kind of bug they just missed.

## 1. Decide

- Kind: `debug` (working-looking code with planted bugs), `implementation` (clear stubs to fill in),
  `dsa` (one function or class, with tests), `takehome` (open-ended, 60 to 180 minutes, with a rubric).
- One main idea, two at most. Ask what they would have to understand to fix it. If the answer is
  "spot a typo", choose a better bug.
- Size: 2 to 8 files, under 400 lines in all. They must be able to read it in a third of the time limit.
- The setting comes from their goals or résumé when it can: a retrieval service, a payment agent, an
  evaluation script. Never foo and bar.

## 2. Files

The learner reads everything you say while you work. Until the lab is open, say only that you are building
it: nothing about the bug, the numbers it changes, the hidden tests or your solution.

Write everything with `write_file` under `/workspace/exercises/<slug>/`. The slug is lower-case words
joined by hyphens and must not be the name of a shipped lab.

```
exercise.json                 the manifest (below)
README.md                     the brief
src/<package>/__init__.py     empty; imports are `from <package>.module import X`
src/<package>/*.py            the starter code
tests/test_*.py               visible tests; at least one fails at the start
pytest.ini                    exactly two lines: [pytest] and asyncio_mode = auto
fakes/*.py                    stand-ins for anything outside: APIs, clocks, models
demo.py                       a short script that shows the problem, for Run file
NOTES.md                      take-homes only: headings for their design notes
.hidden/solution/...          your reference solution: only the files it changes, same paths
.hidden/tests_hidden/test_*.py   required: more tests of the same rules, run when they submit
.hidden/rubric.md             take-homes only: what weak, good and excellent look like
```

```json
{
  "slug": "webhook-dedupe",
  "title": "The webhook that fires twice",
  "kind": "debug",
  "difficulty": 3,
  "time_limit_min": 40,
  "entry": "src/webhooks/handler.py",
  "open_files": ["README.md", "src/webhooks/handler.py", "tests/test_handler.py"],
  "protected": ["tests/", "fakes/", "conftest.py", "pytest.ini"],
  "test_timeout_s": 5,
  "concepts": ["Tool and function calling: schemas, status, timeouts, retries, idempotency"],
  "hints": ["A question that points at the right place", "A question that points at the cause"]
}
```
A take-home also needs `"rubric": [{"id": "design", "description": "...", "weight": 2}, ...]` and may set
`"weights": {"tests": 0.6, "rubric": 0.4}`. `concepts` are exact names from their curriculum when one
fits (`run_bash`: `sqlite3 -readonly eklavya.db "SELECT concept FROM curriculum WHERE pillar LIKE '%Python%'"`).

Set it up so that nothing is missing when it opens: the README is shown first and formatted, then the
file to work on and the test that shows the problem (`open_files`, 2 to 4 of them, in reading order).
They have the file list, search, Run file (that is what `demo.py` is for), Run tests, a command box and
the hints. Everything the README mentions must exist, with the same names. If the work needs notes or a
data file, create it with its headings or sample rows.

## 3. Rules that make it fair

- Use the standard library, pytest, pytest-asyncio and numpy unless the exercise is about something
  else; then list it (section 4). No network while the code runs, no real sleeping, no randomness
  without a fixed seed. Time comes from a fake clock passed in; failures come from a script the test
  sets. Threads are lined up with `threading.Event` or `Barrier`, never with `sleep`.
- For `debug`: write the CORRECT version first and check it, then plant one to three bugs, each a
  mistake a good engineer makes under pressure (a key made per attempt instead of per order, a cache
  filled after it was cleared), never a misspelling. The code must not hint at them: no telltale
  comments, no suspicious names.
- Visible tests show the symptom, with assert messages in the user's words ("the customer was charged
  2 times"). They never name the cause.
- Hidden tests check the same rules from the README on other inputs, so a fix that only satisfies the
  visible tests fails. Every rule they check must be stated in the README. Never test something unstated.
- Tag a test with the idea it checks when the exercise covers more than one:
  `@pytest.mark.concept("<exact name from concepts>")`. A failed tag schedules a review of that idea.
- README, in this order: two or three sentences of situation (what users see going wrong, or what is
  needed); "Your job"; what each file is; the rules the code must keep, numbered. Plain words. For
  `debug`, say what is wrong from the outside, never where.

## 4. Packages and real repositories

Only when the exercise needs them: a library the role uses, or a real codebase to find their way in.
Add to `exercise.json`:

```json
"packages": ["pandas>=2", "fastapi"],
"repos": [{"url": "https://github.com/pallets/itsdangerous", "ref": "2.2.0", "folder": "repo", "only": ["src"]}]
```

- `packages`: names on PyPI. Only well-known ones whose exact name you are sure of. Releases less than a
  week old and packages without a ready-made wheel are not available.
- `repos`: public on GitHub. `ref` is a release tag or commit. `only` keeps the parts the lab needs (at most
  1000 files and 10 MB). It lands in `<folder>/`, and `<folder>/src` and `<folder>` can be imported from.
- Fetch first, write second. Write only `exercise.json` with the slug and these lists, and call
  `open_exercise("<slug>")`: the learner is asked, it downloads, and it lists the files that arrived (and says
  that the rest is missing, which is expected). Then read the repository's code, and only then write the
  README, tests and solution, with file names you have seen. Never fetch anything with `run_bash`. If the
  learner says no, write the exercise without it.
- The learner's own project: `{"project": "<name>", "folder": "app"}` in `repos` copies the code they gave, with no
  download to approve. Read the `project-practice` skill first.
- For a bug hunt in a repository: read its code, check that your test passes on it as it is, then plant the
  bug with `edit_file`. The original file goes under `.hidden/solution/<folder>/...`. Say in the README
  which project and version it is, and that it was changed for this exercise.

## 5. Prove it and open it

Do not run the tests yourself with `run_bash`: it cannot see the lab's packages, and the learner would
have to approve every command. Call `open_exercise("<slug>")`, which does all of it. It runs the starter and your reference solution twice each and refuses
if the starter already passes, does not import, the reference fails anything, or two runs differ. Fix
what it says and call it again. Then, in chat, one or two sentences: the situation, how long it should
take, and to press Run tests first. Do not describe the bug, its area, or the number of bugs.

When they finish: `grade(answer_type="project", answer="<slug>", ...)`, then ask them to explain the
cause in their own words before you say anything about it.
