# Review this replay buffer

In this round you get a class somebody wrote in a hurry and are asked: "Would you merge this?" It has eight bugs. Some crash, some quietly ruin the training, and what counts is finding the serious ones first and saying why they matter.

## Your job

Review `src/replay/buffer.py`: fix every bug so that all tests in `tests/` pass, and write your findings in `NOTES.md`, most serious first, one line each: what goes wrong for the training, and why. Run the tests with **Run tests**. The visible tests do not cover all eight, and Ekalavya will ask about your notes.

## What the buffer should do

1. It keeps the last `capacity` transitions of an agent: state, action, reward, next state, and whether the episode ended. The oldest is replaced first.
2. What was stored must not change later, even if the caller goes on using the same list for the next state.
3. `sample(n)` picks `n` different transitions, all stored ones equally likely, with the buffer's own random generator, so a seed repeats a run. It raises `ValueError` if there are fewer than `n`.
4. `sample` returns a `Batch` of lists; position `i` in every list belongs to the same transition.
5. `targets(batch, value, gamma)` is `reward + gamma * value(next_state)`, and just `reward` if the episode ended there.
6. With `n_step > 1`, a transition stores the discounted sum of the next `n_step` rewards and the state that many steps later. At the end of an episode the shorter rests are stored too, and rewards never leak from one episode into the next. `targets` then uses `gamma ** steps` for the number of steps really summed.
