"""Count votes, with a rule for ties."""
from ._topics import CORE

TITLE, LEVEL, TOPIC, MINUTES = "The show of hands", 1, CORE, 8
STATEMENT = """Each entry of `votes` is the name somebody voted for. Return the name with the most votes. If several names have that
many, return the one that reached that number first."""
PARAMS, RETURNS = [("votes", "str[]")], "str"
LIMITS = ["1 to 100 000 votes", "a name is 1 to 10 small letters"]
SAMPLES = [[["mira", "tom", "tom", "mira"]]]
WHY = "Both have two votes. `tom` had two after the third vote, `mira` only after the fourth."
IDEA = "Count as you go and take a new leader only when its count is strictly higher than the best so far. Then the one who got there first stays."


def solve(votes):
    count, best = {}, ""
    for name in votes:
        count[name] = count.get(name, 0) + 1
        if count[name] > count.get(best, 0):
            best = name
    return best


def slow(votes):
    best, name = 0, ""
    for i, v in enumerate(votes):
        n = votes[:i + 1].count(v)
        if n > best:
            best, name = n, v
    return name


def edges():
    return [[["a"]], [["a", "b"]], [["b", "a", "a", "b", "b", "a"]], [["x", "y", "z", "z"]]]


def small(r):
    return [[r.choice(["ann", "bo", "cy"]) for _ in range(r.randint(3, 14))]]


def big(r):
    names = ["".join(r.choice("abcdefgh") for _ in range(6)) for _ in range(5000)]
    return [[[r.choice(names) for _ in range(100_000)]]]
