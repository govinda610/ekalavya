import pytest

from docsearch.access import Directory
from docsearch.service import SearchService
from fakes.store import DocumentStore

DOCS = [
    {"id": "hr-1", "owner": "hana", "groups": ["hr"], "text": "salary bands 2026 engineering"},
    {"id": "hr-2", "owner": "hana", "groups": ["hr", "finance"], "text": "salary budget 2026"},
    {"id": "wiki", "owner": "omar", "groups": ["everyone"], "text": "how salary reviews work"},
    {"id": "note", "owner": "sam", "groups": [], "text": "my salary questions 2026"},
]


def make():
    directory = Directory({"hana": {"hr", "everyone"}, "sam": {"sales", "everyone"}, "fay": {"finance", "everyone"}})
    store = DocumentStore(DOCS)
    return SearchService(store, directory), directory, store


def ids(docs):
    return [d["id"] for d in docs]


def test_each_person_sees_only_their_documents():
    service, _, _ = make()
    assert set(ids(service.search("sam", "salary 2026", k=5))) == {"wiki", "note"}


def test_one_shared_group_is_enough():
    service, _, _ = make()
    assert "hr-2" in ids(service.search("fay", "salary budget", k=5)), "Finance could not open its own budget"


def test_the_second_person_does_not_get_the_first_persons_answer():
    service, _, _ = make()
    service.search("hana", "salary 2026", k=5)
    assert "hr-1" not in ids(service.search("sam", "salary 2026", k=5)), "Sales was shown the HR salary file"


def test_leaving_a_group_takes_effect_at_once():
    service, directory, _ = make()
    assert "hr-2" in ids(service.search("hana", "budget", k=5))
    directory.set_groups("fay", {"everyone"})
    assert "hr-2" not in ids(service.search("fay", "budget", k=5))


def test_forbidden_documents_do_not_use_up_places():
    service, _, _ = make()
    assert ids(service.search("sam", "salary bands 2026 engineering", k=2)) == ["note", "wiki"]


def test_the_see_also_box_follows_the_same_rules():
    service, _, _ = make()
    assert set(ids(service.similar("sam", "wiki"))) == {"note"}, "the see-also box leaked an HR title"
    with pytest.raises(PermissionError):
        service.similar("sam", "hr-1")


def test_asking_again_uses_the_cache():
    service, _, store = make()
    service.search("sam", "salary", k=2)
    service.search("sam", "salary", k=2)
    assert store.searches == 1
