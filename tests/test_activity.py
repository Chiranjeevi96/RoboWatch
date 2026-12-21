import logging
import re

import pytest

from robowatch.errors import (DuplicateRobotError, InvalidReadingError,
                              UnknownRobotError)
from robowatch.models import Fleet
from robowatch.alerts import Monitor
from robowatch.storage import Storage


def make_monitor():
    storage = Storage()
    return Monitor(Fleet(), storage), storage


def test_activity_comes_back_newest_first_with_all_fields():
    storage = Storage()
    storage.log_activity("alice", "login", "from the dashboard", "t1")
    storage.log_activity("bob", "robot_added", "R7", "t2")
    entries = storage.get_activity()
    assert [e.action for e in entries] == ["robot_added", "login"]
    newest = entries[0]
    assert (newest.timestamp, newest.actor, newest.details) == ("t2", "bob",
                                                                "R7")


def test_activity_can_be_filtered():
    storage = Storage()
    storage.log_activity("alice", "login", "", "t1")
    storage.log_activity("bob", "login", "", "t2")
    storage.log_activity("alice", "robot_added", "R1", "t3")
    assert len(storage.get_activity(actor="alice")) == 2
    assert len(storage.get_activity(action="login")) == 2
    assert len(storage.get_activity(actor="alice", action="login")) == 1
    assert len(storage.get_activity(limit=1)) == 1


def test_filter_text_cannot_inject_sql():
    storage = Storage()
    storage.log_activity("alice", "login", "", "t1")
    storage.log_activity("bob", "login", "", "t2")
    # A hostile "actor" tries to turn the filter into "match everything".
    assert storage.get_activity(actor="x' OR '1'='1") == []
    # A hostile "action" tries to delete the table.
    storage.get_activity(action="login'; DROP TABLE activity_log; --")
    assert len(storage.get_activity()) == 2


def test_default_timestamp_is_utc_text():
    storage = Storage()
    storage.log_activity("alice", "login")
    stamp = storage.get_activity()[0].timestamp
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", stamp)


def test_activity_is_undone_together_with_a_failed_transaction():
    storage = Storage()
    with pytest.raises(ValueError):
        with storage.transaction():
            storage.log_activity("alice", "robot_added", "R1")
            raise ValueError("boom")
    assert storage.get_activity() == []


def test_monitor_logs_who_added_a_robot():
    monitor, storage = make_monitor()
    monitor.add_robot("R1", actor="alice")
    monitor.add_robot("R2")
    entries = storage.get_activity(action="robot_added")
    assert [(e.actor, e.details) for e in entries] == [("system", "R2"),
                                                       ("alice", "R1")]
    assert storage.robot_labels() == ["R1", "R2"]


def test_adding_a_duplicate_robot_is_refused_and_not_logged_twice():
    monitor, storage = make_monitor()
    monitor.add_robot("R1")
    with pytest.raises(DuplicateRobotError):
        monitor.add_robot("R1")
    assert len(storage.get_activity(action="robot_added")) == 1


def test_monitor_logs_every_alert_it_raises():
    monitor, storage = make_monitor()
    monitor.add_robot("R1")
    monitor.report("R1", temperature=85, battery_level=80, timestamp="t1")
    entries = storage.get_activity(action="alert_raised")
    assert len(entries) == 1
    assert entries[0].actor == "system"
    assert "R1" in entries[0].details


def test_unknown_robot_is_refused_and_logged_as_a_warning(caplog):
    monitor, storage = make_monitor()
    with caplog.at_level(logging.WARNING, logger="robowatch"):
        with pytest.raises(UnknownRobotError):
            monitor.report("R9", temperature=50, battery_level=50)
    assert "R9" in caplog.text
    assert storage.count_readings() == 0


def test_invalid_reading_is_refused_and_nothing_is_saved(caplog):
    monitor, storage = make_monitor()
    monitor.add_robot("R1")
    with caplog.at_level(logging.WARNING, logger="robowatch"):
        with pytest.raises(InvalidReadingError):
            monitor.report("R1", temperature="hot", battery_level=50)
    assert "hot" in caplog.text
    assert storage.count_readings() == 0
    assert monitor.fleet.robots["R1"].readings == []


def test_critical_alert_is_a_warning_in_the_technical_log(caplog):
    monitor, _ = make_monitor()
    monitor.add_robot("R1")
    with caplog.at_level(logging.INFO, logger="robowatch"):
        monitor.report("R1", temperature=85, battery_level=80,
                       timestamp="t1")
    alert_records = [r for r in caplog.records if "Alert" in r.getMessage()]
    assert len(alert_records) == 1
    assert alert_records[0].levelno == logging.WARNING
