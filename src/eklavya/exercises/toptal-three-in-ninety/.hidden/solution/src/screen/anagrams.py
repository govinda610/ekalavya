def group(words: list[str]) -> list[list[str]]:
    groups: dict[str, dict[str, None]] = {}
    for word in words:
        key = "".join(sorted(c for c in word.lower() if c.isalnum()))
        if key:
            groups.setdefault(key, {})[word] = None
    return [list(g) for g in groups.values()]
