import time


class LRUCache:
    def __init__(self, capacity: int, clock=time.monotonic):
        pass

    def get(self, key, default=None):
        raise NotImplementedError

    def put(self, key, value, ttl: float | None = None) -> None:
        raise NotImplementedError

    def __len__(self) -> int:
        raise NotImplementedError

    def __contains__(self, key) -> bool:
        raise NotImplementedError

    def get_or_make(self, key, make, ttl: float | None = None):
        raise NotImplementedError
