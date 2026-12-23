import random
from collections import deque
from dataclasses import dataclass


@dataclass
class Batch:
    states: list
    actions: list
    rewards: list
    next_states: list
    ended: list
    steps: list


class ReplayBuffer:
    def __init__(self, capacity: int, n_step: int = 1, gamma: float = 0.99, seed: int | None = None, items=[]):
        self.capacity = capacity
        self.n_step = n_step
        self.gamma = gamma
        self.rng = random.Random(seed)
        self.items = items
        self.next = 0
        self.recent = deque()

    def __len__(self) -> int:
        return len(self.items)

    def add(self, state, action, reward, next_state, ended) -> None:
        self.recent.append((state, action, reward, next_state, ended))
        if ended:
            while self.recent:
                self._store()
                self.recent.popleft()
        elif len(self.recent) == self.n_step:
            self._store()

    def _store(self) -> None:
        """Store the oldest recent transition with the rewards that followed it."""
        state, action = self.recent[0][:2]
        total = 0.0
        for i, step in enumerate(self.recent):
            total += self.gamma * i * step[2] if i else step[2]
        next_state, ended = self.recent[-1][3:]
        item = (state, action, total, next_state, ended, len(self.recent))
        self.recent.popleft()
        if len(self.items) < self.capacity:
            self.items.append(item)
        else:
            self.items[self.next] = item
            self.next = (self.next + 1) % self.capacity

    def sample(self, n: int) -> Batch:
        picked = [self.items[random.randint(0, len(self.items) - 1)] for _ in range(n)]
        return Batch(*map(list, zip(*picked)))


def targets(batch: Batch, value, gamma: float) -> list[float]:
    """What the value function should say for each transition of the batch."""
    return [r + gamma * value(s) * end for r, s, end in zip(batch.rewards, batch.next_states, batch.ended)]
