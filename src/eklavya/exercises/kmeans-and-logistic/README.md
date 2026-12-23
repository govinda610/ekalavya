# From a table to two models in 45 minutes

Screens for data-science freelancers often go like this: here is a table, cluster it, then classify it, explain as you go. The from-scratch version asks for both models without a library.

## Your job

Write the functions in `src/fromscratch/models.py` with NumPy only. Run the tests with **Run tests**.

## Rules

1. `split(y, share, rng)` returns `(train, test)` indices: no overlap, nothing lost, and every class gives `round(share * its size)` of its rows to the test part, chosen at random.
2. `nearest(x, centres)` returns the index of the closest centre for each row, without a Python loop over rows. Ties go to the lower index.
3. `kmeans(x, k, rng, rounds=100)` starts from `k` different rows, then repeats: assign, move each centre to the mean of its rows. A centre without rows moves to the row that is farthest from its own centre. It stops early when nothing changes. Returns `(centres, labels, inertia)`; inertia is the sum of squared distances.
4. `fit_logistic(x, y, rate, steps, l2)` returns `(w, b)` by gradient descent from zeros on the mean log loss plus `l2 / 2 * sum(w ** 2)`. The bias is not penalised. Scores of +-1000 must not give NaN or a warning.
5. `macro_f1(y, guess)` is the plain mean of each class's F1 over the classes in `y`; a class that is never guessed has F1 0.
