class HourlyFee:
    def __init__(self, cents: int, free_minutes: int = 0):
        raise NotImplementedError


class DailyCap:
    def __init__(self, fee, cents: int):
        raise NotImplementedError


class ChargingFee:
    def __init__(self, fee, cents_per_hour: int):
        raise NotImplementedError
