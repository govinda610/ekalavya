# Fair numbers from an unfair coin

You have a coin that shows heads with an unknown probability `p`, neither 0 nor 1. The interviewer wants code, a proof, and the expected number of tosses.

## Your job

Write the functions in `src/chance/coins.py`. `toss()` returns `True` for heads. Run the tests with **Run tests**.

## Rules

1. `fair(toss)` returns `True` or `False` with probability 1/2 each, whatever `p` is. It uses the simplest correct method: pairs of tosses, and the first toss of the first pair that differs.
2. `expected_tosses(p)` is the expected number of tosses `fair` needs. Work it out; do not simulate.
3. `below(n, bit)` returns a whole number from 0 to `n - 1`, all equally likely, from a fair `bit()`. It takes as few bits per try as possible, highest bit first, and tries again when the number is too large. `below(1, bit)` uses no bits.
4. `biased(p, bit)` returns `True` with probability exactly `p`, a `Fraction`, using a fair `bit()`: compare the binary digits of `p` with random bits until they differ. It needs 2 bits on average.
5. `streak(p, k)` is the expected number of tosses until `k` heads in a row, as a `Fraction` when `p` is one.
