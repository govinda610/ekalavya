"""Alternate two lists."""
from ._topics import CORE

TITLE, LEVEL, TOPIC, MINUTES = "Two playlists", 1, CORE, 8
STATEMENT = """Two friends make one playlist from their own. They take songs in turns, `first` begins, and each list keeps its
order. A song that is already in the new playlist is left out, and that person's turn is over. When one list is used up, the rest
of the other follows, still without repeats. Return the new playlist."""
PARAMS, RETURNS = [("first", "str[]"), ("second", "str[]")], "str[]"
LIMITS = ["each list has 1 to 50 000 songs", "a song is 1 to 20 small letters"]
SAMPLES = [[["sun", "rain", "wind"], ["rain", "snow"]]]
WHY = "sun, rain (from the second), then `rain` again is skipped, snow, and wind is left over."
IDEA = "Go through the positions 0, 1, 2 ... and look at both lists at each. A set of songs already used makes the check for a repeat quick; searching the playlist itself does not."


def solve(first, second):
    seen, out = set(), []
    for i in range(max(len(first), len(second))):
        for songs in (first, second):
            if i < len(songs) and songs[i] not in seen:
                seen.add(songs[i])
                out.append(songs[i])
    return out


def slow(first, second):
    out = []
    for i in range(max(len(first), len(second))):
        for songs in (first, second):
            if i < len(songs) and songs[i] not in out:
                out.append(songs[i])
    return out


def edges():
    return [[["a"], ["a"]], [["a", "a", "a"], ["b"]], [["a"], ["b", "c", "d", "a"]], [["x", "y"], ["y", "x"]]]


def small(r):
    return [[r.choice("abcdefgh") for _ in range(r.randint(1, 8))] for _ in range(2)]


def big(r):
    return [[[f"{chr(97 + i % 26)}{'abcdefghij'[i // 26 % 10]}" + "".join("abcdefghij"[int(d)] for d in str(i + k)) for i in range(50_000)] for k in (0, 60_000)]]
