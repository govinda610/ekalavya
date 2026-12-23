class Database:
    def __init__(self):
        pass

    # --- level 1 ---

    def set(self, key: str, field: str, value: str) -> None:
        raise NotImplementedError

    def get(self, key: str, field: str) -> str | None:
        raise NotImplementedError

    def delete(self, key: str, field: str) -> bool:
        raise NotImplementedError

    # --- level 2 ---

    def scan(self, key: str, prefix: str = "") -> str:
        raise NotImplementedError

    # --- level 3 ---

    def set_at(self, key: str, field: str, value: str, now: int, ttl: int | None = None) -> None:
        raise NotImplementedError

    def get_at(self, key: str, field: str, now: int) -> str | None:
        raise NotImplementedError

    def delete_at(self, key: str, field: str, now: int) -> bool:
        raise NotImplementedError

    def scan_at(self, key: str, now: int, prefix: str = "") -> str:
        raise NotImplementedError

    # --- level 4 ---

    def get_when(self, key: str, field: str, now: int, at: int) -> str | None:
        raise NotImplementedError

    def rollback(self, now: int, at: int) -> None:
        raise NotImplementedError
