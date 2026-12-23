from fractions import Fraction
from typing import Callable


def fair(toss: Callable[[], bool]) -> bool:
    raise NotImplementedError


def expected_tosses(p: float) -> float:
    raise NotImplementedError


def below(n: int, bit: Callable[[], bool]) -> int:
    raise NotImplementedError


def biased(p: Fraction, bit: Callable[[], bool]) -> bool:
    raise NotImplementedError


def streak(p, k: int):
    raise NotImplementedError
