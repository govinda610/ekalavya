import heapq
import threading
import time
from collections import OrderedDict

_MISSING = object()


class LRUCache:
    def __init__(self, capacity: int, clock=time.monotonic):
        if capacity < 1:
            raise ValueError("the capacity must be at least 1")
        self.capacity, self.clock = capacity, clock
        self.hits = self.misses = 0
        self._entries: OrderedDict = OrderedDict()     # key -> (value, expires), least recently used first
        self._expiry: list = []                        # heap of (expires, number, key), some out of date
        self._number = 0
        self._making: dict = {}
        self._lock = threading.RLock()

    def get(self, key, default=None):
        with self._lock:
            value = self._find(key)
            self._count(value)
            return default if value is _MISSING else value

    def put(self, key, value, ttl: float | None = None) -> None:
        with self._lock:
            self._drop_expired()
            expires = None if ttl is None else self.clock() + ttl
            self._entries.pop(key, None)
            if ttl is not None and ttl <= 0:
                return
            if len(self._entries) >= self.capacity:
                self._entries.popitem(last=False)
            self._entries[key] = (value, expires)
            if expires is not None:
                self._number += 1
                heapq.heappush(self._expiry, (expires, self._number, key))

    def __len__(self) -> int:
        with self._lock:
            self._drop_expired()
            return len(self._entries)

    def __contains__(self, key) -> bool:
        with self._lock:
            self._drop_expired()
            return key in self._entries

    def get_or_make(self, key, make, ttl: float | None = None):
        counted = False
        while True:
            with self._lock:
                value = self._find(key)
                if not counted:
                    self._count(value)
                    counted = True
                if value is not _MISSING:
                    return value
                running = self._making.get(key)
                if running is None:
                    mine = self._making[key] = {"ready": threading.Event()}
            if running is not None:
                running["ready"].wait()
                if "value" in running:
                    return running["value"]
                continue                               # the maker failed: try again ourselves
            try:
                mine["value"] = make()
                self.put(key, mine["value"], ttl)
                return mine["value"]
            finally:
                with self._lock:
                    del self._making[key]
                mine["ready"].set()

    def _find(self, key):
        self._drop_expired()
        if key not in self._entries:
            return _MISSING
        self._entries.move_to_end(key)
        return self._entries[key][0]

    def _count(self, value) -> None:
        if value is _MISSING:
            self.misses += 1
        else:
            self.hits += 1

    def _drop_expired(self) -> None:
        now = self.clock()
        while self._expiry and self._expiry[0][0] <= now:
            expires, _, key = heapq.heappop(self._expiry)
            if key in self._entries and self._entries[key][1] == expires:   # not replaced since
                del self._entries[key]
