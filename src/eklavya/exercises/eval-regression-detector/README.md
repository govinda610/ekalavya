# Did the new prompt make it worse?

Before every release your team runs 200 test questions against the old and the new version of an assistant. Somebody looks at two percentages and decides. Twice a drop of two points was shipped as noise and turned out to be real; last week a release was blocked for a day because of noise.

Build the check that decides, and be ready to defend it in a 45-minute call.

## Your job

1. Write `compare` in `src/evalgate/compare.py` by the rules below. Run the tests with **Run tests**.
2. Fill in `NOTES.md`: your design, what it gets wrong, and what you would do with another day. It is part of the submission and is graded.
3. Add your own tests in `tests/test_mine.py` for the cases you find worth checking. They are read, not run, by the grader.

You have two hours. Cutting scope is fine if you say so.

## The data

Each run is a list of `{"question": str, "category": str, "scores": [0.0 to 1.0, ...]}`, one score per repetition; the number of repetitions can differ. Use only the standard library.

## Rules

1. A question's score is the mean of its repetitions. Only questions in both runs are compared; the others are listed in `report.unmatched`, sorted. A question twice in one run, a score outside 0 to 1, or no scores raises `ValueError`. No common question raises `ValueError`.
2. `report.difference` is the mean over the common questions of new minus old.
3. `report.interval` is a 95% confidence interval for it, from a bootstrap that resamples questions, not single repetitions: `resamples` rounds with `random.Random(seed)`, percentiles 2.5 and 97.5.
4. `report.p_value` comes from a paired sign-flip test: in each round every question's difference keeps or changes its sign at random; it is the share of rounds, plus one in both counts, whose absolute mean is at least as large as the observed one.
5. `report.verdict` is `"worse"` if the whole interval lies below `-tolerance`; `"unclear"` if the interval reaches below `-tolerance` but not completely; otherwise `"fine"`.
6. `report.flaky` lists questions, sorted, whose repetitions in either run differ by 0.5 or more. They still count.
7. `report.categories` maps each category to its difference, for categories with at least `min_category` common questions. `report.hidden_drop` lists categories, sorted, that fall by more than `category_tolerance` although the verdict is not `"worse"`.
8. The same input and seed give the same report, whatever the order of the questions.
