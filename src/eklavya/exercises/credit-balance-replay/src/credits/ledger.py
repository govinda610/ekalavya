class CreditLedger:
    def __init__(self):
        pass

    def grant(self, grant_id: str, amount: int, start: int, end: int) -> None:
        raise NotImplementedError

    def charge(self, amount: int, time: int) -> None:
        raise NotImplementedError

    def balance(self, time: int) -> int:
        raise NotImplementedError

    def remaining(self, time: int) -> dict[str, int]:
        raise NotImplementedError

    def owed(self, time: int) -> int:
        raise NotImplementedError
