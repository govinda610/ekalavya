from garage.fees import HourlyFee
from garage.garage import Garage, Spot


class Clock:
    now = 0

    def __call__(self):
        return self.now


def make(*sizes, fees=None):
    from garage.garage import Car, Motorbike, Van
    clock = Clock()
    spots = [Spot(f"{s[0]}{i}", s.rstrip("+"), charger=s.endswith("+")) for i, s in enumerate(sizes)]
    return Garage(spots, fees or {Motorbike: HourlyFee(100), Car: HourlyFee(300), Van: HourlyFee(500)}, clock), clock
