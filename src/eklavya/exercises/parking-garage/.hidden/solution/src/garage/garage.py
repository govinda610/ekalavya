from dataclasses import dataclass

SIZES = ("small", "medium", "large")


class Full(Exception):
    """No spot is large enough and free."""


@dataclass(frozen=True)
class Spot:
    name: str
    size: str
    charger: bool = False


@dataclass(frozen=True)
class Vehicle:
    plate: str
    size = "large"
    wants_charger = False


class Motorbike(Vehicle):
    size = "small"


class Car(Vehicle):
    size = "medium"


class Van(Vehicle):
    size = "large"


class ElectricCar(Car):
    wants_charger = True


@dataclass(frozen=True)
class Ticket:
    plate: str
    spot: str
    entered: int


class Garage:
    def __init__(self, spots: list, fees: dict, clock):
        self.spots, self.fees, self.clock = spots, fees, clock
        self._inside: dict[Ticket, tuple[Vehicle, Spot]] = {}

    def enter(self, vehicle: Vehicle) -> Ticket:
        if any(v.plate == vehicle.plate for v, _ in self._inside.values()):
            raise ValueError(f"{vehicle.plate} is inside already")
        fitting = [s for s in self._free() if SIZES.index(s.size) >= SIZES.index(vehicle.size)]
        if not fitting:
            raise Full
        spot = min(fitting, key=lambda s: (s.charger != vehicle.wants_charger, SIZES.index(s.size)))
        ticket = Ticket(vehicle.plate, spot.name, self.clock())
        self._inside[ticket] = (vehicle, spot)
        return ticket

    def leave(self, ticket: Ticket) -> int:
        if ticket not in self._inside:
            raise ValueError("this ticket is not in use")
        vehicle, spot = self._inside.pop(ticket)
        fee = next(self.fees[kind] for kind in type(vehicle).__mro__ if kind in self.fees)
        return fee.price(self.clock() - ticket.entered, spot.charger)

    def free(self, size: str) -> int:
        return sum(s.size == size for s in self._free())

    def _free(self) -> list:
        taken = {spot.name for _, spot in self._inside.values()}
        return [s for s in self.spots if s.name not in taken]
