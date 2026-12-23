from crmsync.sync import push_contacts
from fakes.crm import FakeClock, FakeCRM


def people(n, bad=()):
    return [{"id": f"c{i}", "email": "broken" if i in bad else f"p{i}@x.org"} for i in range(n)]


def test_a_broken_batch_does_not_stop_the_next_one():
    crm = FakeCRM([("no_answer", 0), ("ok", None)])
    report = push_contacts(people(8), crm, FakeClock())
    assert crm.calls[1] == ["c5", "c6", "c7"] and len(report.saved) == 8


def test_every_contact_is_in_exactly_one_list():
    crm = FakeCRM([("busy", {"c0", "c4"}), ("no_answer", 1), ("busy", {"c0"}), ("busy", {"c0"})])
    report = push_contacts(people(9, bad={2, 7}), crm, FakeClock(), rounds=3)
    assert sorted(report.saved + report.invalid + report.gave_up) == [f"c{i}" for i in range(9)]
    assert report.invalid == ["c2", "c7"]


def test_leftovers_are_regrouped_into_full_batches():
    crm = FakeCRM([("busy", {"c0", "c1", "c2"}), ("busy", {"c5", "c6"})])
    push_contacts(people(10), crm, FakeClock())
    assert crm.calls[2] == ["c0", "c1", "c2", "c5", "c6"]


def test_nothing_to_do():
    crm, clock = FakeCRM(), FakeClock()
    report = push_contacts([], crm, clock)
    assert (report.saved, report.invalid, report.gave_up, crm.calls, clock.sleeps) == ([], [], [], [], [])
