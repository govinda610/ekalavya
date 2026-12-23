import pytest

from agentrun.log import EventLog


def test_events_come_back_in_order(tmp_path):
    log = EventLog(tmp_path / "run.log")
    assert log.read() == []
    log.append({"a": 1}); log.append({"b": "two\nlines"})
    assert EventLog(tmp_path / "run.log").read() == [{"a": 1}, {"b": "two\nlines"}]


def test_a_half_written_last_line_is_ignored_then_removed(tmp_path):
    path = tmp_path / "run.log"
    path.write_text('{"a": 1}\n{"b": 2')
    log = EventLog(path)
    assert log.read() == [{"a": 1}]
    log.append({"c": 3})
    assert log.read() == [{"a": 1}, {"c": 3}]


def test_a_broken_line_in_the_middle_is_not_hidden(tmp_path):
    path = tmp_path / "run.log"
    path.write_text('{"a": 1\n{"b": 2}\n')
    with pytest.raises(ValueError):
        EventLog(path).read()
