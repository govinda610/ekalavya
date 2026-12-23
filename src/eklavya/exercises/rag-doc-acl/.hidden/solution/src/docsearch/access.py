class Directory:
    """Who belongs to which groups."""

    def __init__(self, groups: dict[str, set[str]]):
        self._groups = {user: set(names) for user, names in groups.items()}

    def groups_of(self, user: str) -> frozenset[str]:
        return frozenset(self._groups.get(user, ()))

    def set_groups(self, user: str, names: set[str]) -> None:
        self._groups[user] = set(names)


def may_read(user: str, groups: frozenset[str], doc: dict) -> bool:
    if not doc["groups"]:
        return doc["owner"] == user
    return doc["owner"] == user or bool(groups & set(doc["groups"]))
