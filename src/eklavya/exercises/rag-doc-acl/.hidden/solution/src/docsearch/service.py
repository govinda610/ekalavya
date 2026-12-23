from docsearch.access import may_read


class SearchService:
    def __init__(self, store, directory):
        self.store = store
        self.directory = directory
        self._cache: dict = {}

    def search(self, user: str, query: str, k: int = 3) -> list[dict]:
        """The best `k` documents for `query` that `user` may read."""
        groups = self.directory.groups_of(user)
        key = (user, groups, query, k)
        if key not in self._cache:
            ranked = self.store.rank(query)
            self._cache[key] = [d for d in ranked if may_read(user, groups, d)][:k]
        return list(self._cache[key])

    def similar(self, user: str, doc_id: str, k: int = 3) -> list[dict]:
        """Documents like `doc_id`, for the "see also" box."""
        doc = self.store.get(doc_id)
        groups = self.directory.groups_of(user)
        if not may_read(user, groups, doc):
            raise PermissionError(f"{user} may not read {doc_id}")
        others = [d for d in self.store.rank(doc["text"]) if d["id"] != doc_id and may_read(user, groups, d)]
        return others[:k]
