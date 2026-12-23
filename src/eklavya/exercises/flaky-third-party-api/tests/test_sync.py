from crmsync.sync import push_contacts
from fakes.crm import FakeClock, FakeCRM


def people(n, bad=()):
    return [{"id": f"c{i}", "email": "broken" if i in bad else f"p{i}@x.org"} for i in range(n)]


def test_everything_works_in_batches_of_five():
    crm, clock = FakeCRM(), FakeClock()
    report = push_contacts(people(12), crm, clock)
    assert report.saved == [f"c{i}" for i in range(12)]
    assert [len(c) for c in crm.calls] == [5, 5, 2] and clock.sleeps == []


def test_only_the_busy_ones_are_sent_again():
    crm, clock = FakeCRM([("busy", {"c1", "c3"})]), FakeClock()
    report = push_contacts(people(5), crm, clock)
    assert crm.calls[1] == ["c1", "c3"] and len(report.saved) == 5 and clock.sleeps == [1]


def test_an_invalid_contact_is_reported_and_never_resent():
    crm = FakeCRM([("busy", {"c0"})])
    report = push_contacts(people(3, bad={1}), crm, FakeClock())
    assert report.invalid == ["c1"] and report.saved == ["c0", "c2"] and crm.calls[1] == ["c0"]


def test_rate_limit_waits_as_asked_and_costs_no_round():
    crm, clock = FakeCRM([("limit", 30), ("limit", 7)]), FakeClock()
    report = push_contacts(people(2), crm, clock, rounds=1)
    assert report.saved == ["c0", "c1"] and clock.sleeps == [30, 7]


def test_no_answer_is_settled_by_sending_again():
    crm = FakeCRM([("no_answer", 2)])
    report = push_contacts(people(4), crm, FakeClock())
    assert report.saved == ["c0", "c1", "c2", "c3"] and sorted(crm.saved) == report.saved


def test_what_never_works_is_given_up():
    crm, clock = FakeCRM([("busy", {"c0"})] * 3), FakeClock()
    report = push_contacts(people(2), crm, clock, rounds=3)
    assert report.gave_up == ["c0"] and report.saved == ["c1"] and clock.sleeps == [1, 2]
