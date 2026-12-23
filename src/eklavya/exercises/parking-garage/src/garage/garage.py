class Full(Exception):
    """No spot is large enough and free."""


class Spot:
    def __init__(self, name: str, size: str, charger: bool = False):
        raise NotImplementedError


class Motorbike:
    def __init__(self, plate: str):
        raise NotImplementedError


class Car:
    def __init__(self, plate: str):
        raise NotImplementedError


class Van:
    def __init__(self, plate: str):
        raise NotImplementedError


class ElectricCar(Car):
    pass


class Garage:
    def __init__(self, spots: list, fees: dict, clock):
        raise NotImplementedError
