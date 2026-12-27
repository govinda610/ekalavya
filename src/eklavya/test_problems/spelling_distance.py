"""How many edits between two words?"""
from ._topics import DP

TITLE, LEVEL, TOPIC, MINUTES = "Typing mistakes", 4, DP, 25
STATEMENT = """Somebody typed `typed` but meant `meant`. A mistake is one letter too many, one letter missing, one wrong letter, or two neighbouring
letters in the wrong order. Return the least number of mistakes that explains the typed word. A letter takes part in at most one mistake."""
PARAMS, RETURNS = [("typed", "str"), ("meant", "str")], "int"
LIMITS = ["each word has 1 to 1000 small letters"]
SAMPLES = [["recieve", "receive"], ["abc", "yabd"]]
WHY = "`ie` for `ei` is one swap. In the second sample `y` is missing and `c` should be `d`."
IDEA = "Let `best[i][j]` be the answer for the first `i` and first `j` letters. It comes from its neighbours: one letter dropped, one added, one compared; for a swap look two back in both words."


def solve(typed, meant):
    n, m = len(typed), len(meant)
    two, one = None, list(range(m + 1))
    for i in range(1, n + 1):
        row = [i] + [0] * m
        for j in range(1, m + 1):
            v = one[j - 1] if typed[i - 1] == meant[j - 1] else 1 + min(one[j - 1], one[j], row[j - 1])
            if i > 1 and j > 1 and typed[i - 1] == meant[j - 2] and typed[i - 2] == meant[j - 1]:
                v = min(v, two[j - 2] + 1)
            row[j] = v
        two, one = one, row
    return one[m]


def slow(typed, meant):
    if not typed or not meant:
        return len(typed) + len(meant)
    options = [slow(typed[1:], meant[1:]) + (typed[0] != meant[0]), slow(typed[1:], meant) + 1, slow(typed, meant[1:]) + 1]
    if len(typed) > 1 and len(meant) > 1 and typed[0] == meant[1] and typed[1] == meant[0]:
        options.append(slow(typed[2:], meant[2:]) + 1)
    return min(options)


def edges():
    return [["a", "a"], ["a", "b"], ["a", "abc"], ["ab", "ba"], ["aaaa", "a"], ["abcd", "badc"], ["ca", "abc"]]


def small(r):
    return ["".join(r.choice("abc") for _ in range(r.randint(1, 6))) for _ in range(2)]


def big(r):
    word = [r.choice("abcdefgh") for _ in range(1000)]
    other = [c for c in word if r.random() > .1]
    return [["".join(word), "".join(other)]]
