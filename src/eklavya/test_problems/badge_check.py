"""Is a badge code valid?"""
from ._topics import STRINGS

TITLE, LEVEL, TOPIC, MINUTES = "The badge check", 1, STRINGS, 10
STATEMENT = """A door accepts a badge code when all of this is true:

1. it has exactly 8 characters;
2. the first two are capital letters from A to Z;
3. the other six are digits;
4. the last digit equals the sum of the five digits before it, modulo 10.

Return whether the code is accepted."""
PARAMS, RETURNS = [("code", "str")], "bool"
LIMITS = ["`code` has 1 to 100 characters: letters, digits and signs, no spaces"]
SAMPLES = [["QK120418"], ["qk120418"], ["QK120419"]]
WHY = "1 + 2 + 0 + 4 + 1 = 8, which is the last digit. The second code has small letters, the third ends in the wrong digit."
IDEA = "Check the length first, so that the later positions exist. Then compare each part with the exact set of characters allowed."


def solve(code):
    if len(code) != 8 or not all("A" <= c <= "Z" for c in code[:2]) or not all("0" <= c <= "9" for c in code[2:]):
        return False
    return sum(map(int, code[2:7])) % 10 == int(code[7])


def edges():
    return [["A"], ["AB99999"], ["AB999995"], ["AB9999955"], ["A1999995"], ["AB99a995"], ["AB000000"], ["AB-00000"], ["12000003"], ["QK12047"], ["QK1204186"]]


def small(r):
    digits = [r.randint(0, 9) for _ in range(5)]
    return ["ZX" + "".join(map(str, digits)) + str((sum(digits) + r.choice([0, 0, 1])) % 10)]


def big(r):
    return [["AB" * 50]]
