from docsearch.access import Directory
from docsearch.service import SearchService
from fakes.store import DocumentStore


def make(groups, docs):
    directory = Directory(groups)
    return SearchService(DocumentStore(docs), directory), directory


def test_losing_a_group_after_a_cached_answer():
    service, directory = make({"a": {"x"}}, [{"id": "d", "owner": "z", "groups": ["x"], "text": "plan"}])
    assert service.search("a", "plan")
    directory.set_groups("a", set())
    assert service.search("a", "plan") == []


def test_gaining_a_group_after_a_cached_answer():
    service, directory = make({"a": set()}, [{"id": "d", "owner": "z", "groups": ["x"], "text": "plan"}])
    assert service.search("a", "plan") == []
    directory.set_groups("a", {"x"})
    assert [d["id"] for d in service.search("a", "plan")] == ["d"]


def test_a_document_without_groups_is_not_public():
    service, _ = make({"a": {"x"}, "b": {"x"}}, [{"id": "d", "owner": "a", "groups": [], "text": "diary plan"}])
    assert service.search("b", "plan") == [] and len(service.search("a", "plan")) == 1


def test_two_people_in_the_same_groups_keep_their_private_files_apart():
    docs = [{"id": "pa", "owner": "a", "groups": [], "text": "plan"}, {"id": "pb", "owner": "b", "groups": [], "text": "plan"}]
    service, _ = make({"a": {"x"}, "b": {"x"}}, docs)
    assert [d["id"] for d in service.search("a", "plan")] == ["pa"]
    assert [d["id"] for d in service.search("b", "plan")] == ["pb"]


def test_changing_the_returned_list_does_not_change_the_cache():
    service, _ = make({"a": {"x"}}, [{"id": "d", "owner": "z", "groups": ["x"], "text": "plan"}])
    service.search("a", "plan").clear()
    assert len(service.search("a", "plan")) == 1
