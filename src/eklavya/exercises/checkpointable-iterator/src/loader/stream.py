class Stream:
    def __init__(self, data: list, batch: int, seed: int | None = None, epochs: int | None = 1):
        pass

    def __iter__(self):
        return self

    def __next__(self) -> list:
        raise NotImplementedError

    def state(self) -> dict:
        raise NotImplementedError

    def restore(self, state: dict) -> None:
        raise NotImplementedError

    def split(self, rank: int, world: int) -> "Stream":
        raise NotImplementedError
