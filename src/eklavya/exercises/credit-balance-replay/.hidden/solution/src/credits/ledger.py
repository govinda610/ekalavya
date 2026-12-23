import heapq


class CreditLedger:
    def __init__(self):
        self._grants: list[tuple[int, str, int, int]] = []   # (start, id, amount, end)
        self._charges: list[tuple[int, int, int]] = []       # (time, order recorded, amount)

    def grant(self, grant_id: str, amount: int, start: int, end: int) -> None:
        self._grants.append((start, grant_id, amount, end))

    def charge(self, amount: int, time: int) -> None:
        self._charges.append((time, len(self._charges), amount))

    def balance(self, time: int) -> int:
        return sum(self.remaining(time).values())

    def remaining(self, time: int) -> dict[str, int]:
        left, _ = self._replay(time)
        return left

    def owed(self, time: int) -> int:
        _, owed = self._replay(time)
        return owed

    def _replay(self, until: int) -> tuple[dict[str, int], int]:
        """What is left in each grant usable at `until`, and what is owed by then."""
        starting = sorted(self._grants, reverse=True)   # the next one to start is at the end
        usable: list[list] = []                         # heap of [end, id, left]
        owed = 0

        def open_grants(now):
            while starting and starting[-1][0] <= now:
                _, grant_id, amount, end = starting.pop()
                heapq.heappush(usable, [end, grant_id, amount])
            while usable and (usable[0][0] <= now or usable[0][2] == 0):
                heapq.heappop(usable)

        for time, _, amount in sorted(c for c in self._charges if c[0] <= until):
            open_grants(time)
            while amount and usable:
                paid = min(amount, usable[0][2])
                usable[0][2] -= paid
                amount -= paid
                if usable[0][2] == 0:
                    heapq.heappop(usable)
            owed += amount
        open_grants(until)
        return {grant_id: left for end, grant_id, left in usable if left and end > until}, owed
