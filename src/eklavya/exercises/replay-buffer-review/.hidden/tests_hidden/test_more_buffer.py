import random

from replay.buffer import Batch, ReplayBuffer, targets


def fill(buffer, n, ended=()):
    for i in range(n):
        buffer.add([i], i, float(i), [i + 1], i in ended)
    return buffer


def test_a_seed_repeats_a_run_whatever_else_is_random():
    picks = []
    for noise in (1, 2):
        random.seed(noise)
        picks.append(fill(ReplayBuffer(50, seed=7), 30).sample(5).actions)
    assert picks[0] == picks[1]


def test_several_rounds_of_replacement():
    buffer = ReplayBuffer(3)
    for i in range(11):
        buffer.add([i], i, 0.0, [i], False)
        assert sorted(buffer.sample(len(buffer)).actions) == list(range(max(0, i - 2), i + 1)), i


def test_targets_use_the_steps_really_summed():
    batch = Batch([[0]], [0], [1.0], [[1]], [False], [3])
    assert targets(batch, lambda s: 8.0, 0.5) == [2.0]


def test_rewards_do_not_leak_between_episodes():
    buffer = fill(ReplayBuffer(20, n_step=4, gamma=1.0), 6, ended={1, 5})
    batch = buffer.sample(6)
    assert dict(zip(batch.actions, batch.rewards)) == {0: 1, 1: 1, 2: 14, 3: 12, 4: 9, 5: 5}


def test_every_item_is_equally_likely():
    buffer, counts = fill(ReplayBuffer(4, seed=1), 4), [0] * 4
    for _ in range(4000):
        counts[buffer.sample(1).actions[0]] += 1
    assert min(counts) > 850


def test_next_states_are_copied_too():
    buffer, following = ReplayBuffer(2), [5]
    buffer.add([0], 0, 0.0, following, False)
    following[0] = 99
    assert buffer.sample(1).next_states == [[5]]
