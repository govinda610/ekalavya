"""Bug: counting words."""
from ._topics import STRINGS

TITLE, LEVEL, TOPIC, MINUTES = "Repair: the word count", 1, STRINGS, 10
STATEMENT = """The function should return how many different words a line has. Words are separated by one or more spaces, capital letters make no
difference, and the signs `.,!?` at the end of a word are not part of it. A word that is only signs does not count. It gives the wrong
number. Repair it."""
PARAMS, RETURNS = [("line", "str")], "int"
LIMITS = ["1 to 100 000 characters: letters, spaces and the signs `.,!?`"]
SAMPLES = [["Stop,  stop! Who goes there?"]]
WHY = "stop, who, goes, there."
IDEA = "`split(' ')` gives empty words between two spaces; `split()` does not. Lower the letters and strip the signs before the word goes into the set, and drop what is empty afterwards."
BROKEN = """
def solution(line: str) -> int:
    words = set()
    for word in line.split(" "):
        words.add(word)
        word = word.lower().strip(".")
    return len(words)
"""


def solve(line):
    return len({w for x in line.lower().split() if (w := x.rstrip(".,!?"))})


def edges():
    return [["a"], ["a A a. a!?"], ["a   b"], ["... ! ok"], ["Yes. No, yes"], ["a.b a.b."]]


def small(r):
    return [" ".join(r.choice(["Go", "go", "on", "On.", "off!", "?", ""]) for _ in range(9)) + "x"]


def big(r):
    return [[" ".join(r.choice(["alpha", "Beta", "beta.", "gamma!", "Delta"]) for _ in range(15_000))]]
