from abc import ABC, abstractmethod
from dataclasses import dataclass


def _started(minutes: int, length: int) -> int:
    return -(-minutes // length)


class Fee(ABC):
    @abstractmethod
    def price(self, minutes: int, charger: bool = False) -> int:
        """What a stay of this length costs, in cents."""


@dataclass
class HourlyFee(Fee):
    cents: int
    free_minutes: int = 0

    def price(self, minutes: int, charger: bool = False) -> int:
        return 0 if minutes <= self.free_minutes else self.cents * _started(minutes, 60)


@dataclass
class DailyCap(Fee):
    fee: Fee
    cents: int

    def price(self, minutes: int, charger: bool = False) -> int:
        days, rest = divmod(minutes, 24 * 60)
        full = min(self.cents, self.fee.price(24 * 60, charger))
        return days * full + (min(self.cents, self.fee.price(rest, charger)) if rest or not days else 0)


@dataclass
class ChargingFee(Fee):
    fee: Fee
    cents_per_hour: int

    def price(self, minutes: int, charger: bool = False) -> int:
        return self.fee.price(minutes, charger) + (self.cents_per_hour * _started(minutes, 60) if charger else 0)
