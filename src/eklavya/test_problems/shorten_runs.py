"""Write runs of a letter shorter."""
from ._topics import STRINGS

TITLE, LEVEL, TOPIC, MINUTES = "Shorter runs", 2, STRINGS, 12
STATEMENT = """Make a text shorter: wherever the same letter stands three times or more in a row, write the letter once and then how
many there were. Runs of one or two letters stay as they are. Return the new text."""
PARAMS, RETURNS = [("text", "str")], "str"
LIMITS = ["1 to 200 000 small letters"]
SAMPLES = [["aaabbcdddd"], ["xyz"]]
WHY = "`aaa` becomes `a3`, `bb` and `c` stay, `dddd` becomes `d4`."
IDEA = "Find where each run ends, then decide how to write it. The last run has no different letter after it: that is the case people forget."


def solve(text):
    out, i = [], 0
    while i < len(text):
        j = i
        while j < len(text) and text[j] == text[i]:
            j += 1
        out.append(text[i] + str(j - i) if j - i >= 3 else text[i:j])
        i = j
    return "".join(out)


def edges():
    return [["a"], ["aa"], ["aaa"], ["abbb"], ["aabbaabb"], ["z" * 100]]


def small(r):
    return ["".join(r.choice("abc") * r.randint(1, 5) for _ in range(8))]


def big(r):
    return [["q" * 200_000], ["".join(r.choice("ab") for _ in range(200_000))]]
