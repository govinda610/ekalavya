FOREVER = float("inf")


class Database:
    def __init__(self):
        # (key, field) -> [(time set, value or None when deleted, expires), ...], oldest first
        self._history: dict[tuple[str, str], list[tuple]] = {}

    # --- level 1 ---

    def set(self, key: str, field: str, value: str) -> None:
        self.set_at(key, field, value, 0)

    def get(self, key: str, field: str) -> str | None:
        return self.get_at(key, field, 0)

    def delete(self, key: str, field: str) -> bool:
        return self.delete_at(key, field, 0)

    # --- level 2 ---

    def scan(self, key: str, prefix: str = "") -> str:
        return self.scan_at(key, 0, prefix)

    # --- level 3 ---

    def set_at(self, key: str, field: str, value: str, now: int, ttl: int | None = None) -> None:
        self._write(key, field, now, value, FOREVER if ttl is None else now + ttl)

    def get_at(self, key: str, field: str, now: int) -> str | None:
        value, _ = self._state(key, field, now)
        return value

    def delete_at(self, key: str, field: str, now: int) -> bool:
        if self.get_at(key, field, now) is None:
            return False
        self._write(key, field, now, None, FOREVER)
        return True

    def scan_at(self, key: str, now: int, prefix: str = "") -> str:
        fields = sorted(f for k, f in self._history if k == key and f.startswith(prefix))
        found = [(f, self.get_at(key, f, now)) for f in fields]
        return ", ".join(f"{f}({v})" for f, v in found if v is not None)

    # --- level 4 ---

    def get_when(self, key: str, field: str, now: int, at: int) -> str | None:
        return self.get_at(key, field, at)

    def rollback(self, now: int, at: int) -> None:
        for (key, field) in list(self._history):
            value, expires = self._state(key, field, at)
            self._write(key, field, now, value, now + (expires - at))

    def _write(self, key, field, now, value, expires) -> None:
        self._history.setdefault((key, field), []).append((now, value, expires))

    def _state(self, key, field, at) -> tuple:
        """(value, expires) as of time `at`, or (None, FOREVER)."""
        for time, value, expires in reversed(self._history.get((key, field), [])):
            if time <= at:
                return (value, expires) if value is not None and at < expires else (None, FOREVER)
        return None, FOREVER
