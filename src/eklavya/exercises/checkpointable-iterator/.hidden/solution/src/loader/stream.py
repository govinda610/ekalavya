import random


class Stream:
    def __init__(self, data: list, batch: int, seed: int | None = None, epochs: int | None = 1):
        self.data, self.batch, self.seed, self.epochs = data, batch, seed, epochs
        self.rank, self.world = 0, 1
        self.epoch, self.index = 0, 0             # the next batch: which epoch, and which of its batches
        self._order_of: tuple[int, list[int]] | None = None

    def __iter__(self):
        return self

    def __next__(self) -> list:
        batches = (len(self.data) + self.batch - 1) // self.batch
        if self.index * self.world + self.rank >= batches:
            if self.rank >= batches:              # nothing for this machine in any epoch
                raise StopIteration
            self.epoch, self.index = self.epoch + 1, 0
        if self.epochs is not None and self.epoch >= self.epochs:
            self.epoch, self.index = self.epochs, 0
            raise StopIteration
        start = (self.index * self.world + self.rank) * self.batch
        self.index += 1
        return [self.data[i] for i in self._order()[start:start + self.batch]]

    def state(self) -> dict:
        return {"epoch": self.epoch, "index": self.index, "for": self._settings()}

    def restore(self, state: dict) -> None:
        if state["for"] != self._settings():
            raise ValueError(f"this state belongs to a stream with {state['for']}")
        self.epoch, self.index = state["epoch"], state["index"]

    def split(self, rank: int, world: int) -> "Stream":
        if not 0 <= rank < world:
            raise ValueError("rank must be from 0 to world - 1")
        part = Stream(self.data, self.batch, self.seed, self.epochs)
        part.rank, part.world = rank, world
        return part

    def _settings(self) -> dict:
        return {"batch": self.batch, "seed": self.seed, "length": len(self.data), "rank": self.rank, "world": self.world}

    def _order(self) -> list[int]:
        """The order of the current epoch, worked out once per epoch."""
        if self._order_of is None or self._order_of[0] != self.epoch:
            order = list(range(len(self.data)))
            if self.seed is not None:
                random.Random(f"{self.seed}:{self.epoch}").shuffle(order)
            self._order_of = (self.epoch, order)
        return self._order_of[1]
