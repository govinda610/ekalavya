import pytest

from replay.buffer import Batch, ReplayBuffer, targets


def fill(buffer, n, ended=()):
    for i in range(n):
        buffer.add([i], i, float(i), [i + 1], i in ended)
    return buffer


def test_two_buffers_are_two_buffers():
    fill(ReplayBuffer(10), 3)
    assert len(ReplayBuffer(10)) == 0, "a new buffer already has something in it"


@pytest.mark.concept("Mutability, references, identity (is vs ==)")
def test_stored_states_do_not_change_later():
    buffer, state = ReplayBuffer(5), [0]
    for i in range(1, 4):
        old = state
        buffer.add(old, 0, 0.0, [i], False)
        state[0] = i
    assert sorted(buffer.sample(3).states) == [[0], [1], [2]]


def test_the_oldest_is_replaced():
    buffer = fill(ReplayBuffer(3), 5)
    assert sorted(buffer.sample(3).actions) == [2, 3, 4]


def test_a_sample_has_no_repeats_and_enough_items():
    buffer = fill(ReplayBuffer(50), 20)
    for _ in range(20):
        assert len(set(buffer.sample(20).actions)) == 20
    with pytest.raises(ValueError):
        buffer.sample(21)


@pytest.mark.concept("Deep Q-networks: replay buffers and target networks")
def test_nothing_comes_after_the_end_of_an_episode():
    batch = Batch([[0], [1]], [0, 0], [1.0, 2.0], [[1], [2]], [False, True], [1, 1])
    assert targets(batch, value=lambda s: 10.0, gamma=0.5) == [6.0, 2.0]


def test_an_episode_of_several_steps():
    buffer = ReplayBuffer(10, n_step=3, gamma=0.5)
    fill(buffer, 4, ended={3})            # rewards 0, 1, 2, 3
    batch = buffer.sample(4)
    got = {a: (r, s, e, k) for a, r, s, e, k in zip(batch.actions, batch.rewards, batch.next_states, batch.ended, batch.steps)}
    assert got == {0: (0 + 0.5 + 0.5, [3], False, 3), 1: (1 + 1.0 + 0.75, [4], True, 3), 2: (2 + 1.5, [4], True, 2), 3: (3.0, [4], True, 1)}
