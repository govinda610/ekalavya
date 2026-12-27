"""The most used tags."""
from ._topics import CORE

TITLE, LEVEL, TOPIC, MINUTES = "Popular tags", 2, CORE, 12
STATEMENT = """Each post lists its tags with commas between them, such as `food,travel,food`. A tag counts once per post, however often it
is written there, and `Food` is the same tag as `food`. Return the `k` tags that appear in the most posts, in small letters, the most
used first. Tags used equally often come in the order of the alphabet. If there are fewer than `k` tags, return them all."""
PARAMS, RETURNS = [("posts", "str[]"), ("k", "int")], "str[]"
LIMITS = ["1 to 20 000 posts with 1 to 10 tags each", "a tag is 1 to 12 letters; there are no spaces", "`k` is from 1 to 100"]
SAMPLES = [[["food,travel,food", "Travel,art", "art,Food"], 2]]
WHY = "Every tag is in two posts, so the alphabet decides: art, food."
IDEA = "Make a set of the tags of each post, in small letters, then count. Sort by `(-count, tag)`: one key gives both rules."


def solve(posts, k):
    count = {}
    for post in posts:
        for tag in set(post.lower().split(",")):
            count[tag] = count.get(tag, 0) + 1
    return sorted(count, key=lambda t: (-count[t], t))[:k]


def edges():
    return [[["a"], 5], [["a,a,a", "b", "b"], 1], [["B,a", "A,b", "c"], 3], [["z", "y", "x"], 2]]


def small(r):
    return [[",".join(r.choice(["ai", "Ai", "ml", "sql", "SQL", "ops"]) for _ in range(r.randint(1, 5))) for _ in range(6)], r.randint(1, 4)]


def big(r):
    tags = ["".join(r.choice("abcdeFGH") for _ in range(5)) for _ in range(8000)]
    return [[[",".join(r.choice(tags) for _ in range(10)) for _ in range(20_000)], 100]]
