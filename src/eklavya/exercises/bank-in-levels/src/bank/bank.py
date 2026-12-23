class Bank:
    def __init__(self):
        pass

    # --- level 1 ---

    def create(self, now: int, account: str) -> bool:
        raise NotImplementedError

    def deposit(self, now: int, account: str, amount: int) -> int | None:
        raise NotImplementedError

    def transfer(self, now: int, source: str, target: str, amount: int) -> int | None:
        raise NotImplementedError

    # --- level 2 ---

    def top_spenders(self, now: int, n: int) -> list[str]:
        raise NotImplementedError

    # --- level 3 ---

    def schedule(self, now: int, account: str, amount: int, delay: int) -> str | None:
        raise NotImplementedError

    def cancel(self, now: int, account: str, payment: str) -> bool:
        raise NotImplementedError

    # --- level 4 ---

    def merge(self, now: int, first: str, second: str) -> bool:
        raise NotImplementedError

    def balance_at(self, now: int, account: str, at: int) -> int | None:
        raise NotImplementedError
