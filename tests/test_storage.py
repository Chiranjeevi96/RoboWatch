import pytest

from robowatch.alerts import CRITICAL, WARNING, Alert, Monitor
from robowatch.models import Fleet, Reading
from robowatch.storage import Storage


def make_reading(temperature=55.0, battery_level=80, timestamp="t1"):
    return Reading(temperature, battery_level, timestamp)


def test_saved_readings_come_back_in_order():
    storage = Storage()
    storage.save_reading("R1", make_reading(50.5, 90, "t1"))
    storage.save_reading("R1", make_reading(51.5, 85, "t2"))
    readings = storage.get_readings("R1")
    assert [r.timestamp for r in readings] == ["t1", "t2"]
    assert readings[0].temperature == 50.5
    assert readings[1].battery_level == 85


def test_readings_stay_with_their_own_robot():
    storage = Storage()
    storage.save_reading("R1", make_reading(timestamp="a"))
    storage.save_reading("R2", make_reading(timestamp="b"))
    assert [r.timestamp for r in storage.get_readings("R1")] == ["a"]
    assert [r.timestamp for r in storage.get_readings("R2")] == ["b"]


def test_a_robot_is_stored_only_once():
    storage = Storage()
    storage.add_robot("R1")
    storage.add_robot("R1")
    storage.save_reading("R1", make_reading())
    assert storage.robot_labels() == ["R1"]


def test_limit_gives_the_most_recent_readings_oldest_first():
    storage = Storage()
    for n in range(5):
        storage.save_reading("R1", make_reading(timestamp=f"t{n}"))
    recent = storage.get_readings("R1", limit=2)
    assert [r.timestamp for r in recent] == ["t3", "t4"]


def test_alerts_come_back_newest_first_and_can_be_filtered():
    storage = Storage()
    storage.save_alert(Alert("R1", "low_battery", WARNING, "m1", "t1"))
    storage.save_alert(Alert("R2", "high_temperature", CRITICAL, "m2", "t2"))
    storage.save_alert(Alert("R1", "low_battery", CRITICAL, "m3", "t3"))
    assert [a.message for a in storage.get_alerts()] == ["m3", "m2", "m1"]
    assert [a.message for a in storage.get_alerts(label="R1")] == ["m3", "m1"]
    assert [a.message for a in storage.get_alerts(limit=1)] == ["m3"]
    saved = storage.get_alerts(label="R2")[0]
    assert (saved.kind, saved.severity) == ("high_temperature", CRITICAL)


def test_load_fleet_rebuilds_robots_and_their_history():
    storage = Storage()
    storage.save_reading("R1", make_reading(40, 70, "t1"))
    storage.save_reading("R1", make_reading(41, 69, "t2"))
    storage.save_reading("R2", make_reading(60, 20, "t1"))
    fleet = storage.load_fleet()
    assert sorted(fleet.robots) == ["R1", "R2"]
    assert len(fleet.robots["R1"].readings) == 2
    assert fleet.current_status("R1").timestamp == "t2"
    assert fleet.low_battery_robots(30) == ["R2"]


def test_data_survives_closing_and_reopening_a_file(tmp_path):
    path = tmp_path / "sub" / "robowatch.db"
    storage = Storage(str(path))
    storage.save_reading("R1", make_reading(70.1, 89, "t1"))
    storage.close()

    reopened = Storage(str(path))
    readings = reopened.get_readings("R1")
    assert len(readings) == 1
    assert readings[0].temperature == 70.1
    reopened.close()


def test_sql_injection_text_is_stored_as_plain_text():
    storage = Storage()
    nasty = "R1'; DROP TABLE readings; --"
    storage.save_reading(nasty, make_reading(timestamp="t1"))
    assert storage.robot_labels() == [nasty]
    assert len(storage.get_readings(nasty)) == 1
    assert storage.count_readings() == 1       # the table still exists


def test_transaction_undoes_everything_on_error():
    storage = Storage()
    with pytest.raises(ValueError):
        with storage.transaction():
            storage.save_reading("R1", make_reading(timestamp="t1"))
            storage.save_reading("R1", make_reading(timestamp="t2"))
            raise ValueError("something went wrong")
    assert storage.count_readings() == 0
    assert storage.robot_labels() == []


def test_nested_transactions_join_the_outer_one():
    storage = Storage()
    with pytest.raises(ValueError):
        with storage.transaction():
            with storage.transaction():
                storage.save_reading("R1", make_reading(timestamp="t1"))
            storage.save_reading("R1", make_reading(timestamp="t2"))
            raise ValueError("fail after the inner block finished")
    assert storage.count_readings() == 0

    with storage.transaction():
        with storage.transaction():
            storage.save_reading("R1", make_reading(timestamp="t1"))
        storage.save_reading("R1", make_reading(timestamp="t2"))
    assert storage.count_readings() == 2


def test_monitor_saves_readings_and_alerts():
    storage = Storage()
    fleet = Fleet()
    fleet.add_robot("R1")
    monitor = Monitor(fleet, storage)
    monitor.report("R1", temperature=55, battery_level=80, timestamp="t1")
    monitor.report("R1", temperature=85, battery_level=80, timestamp="t2")
    assert storage.count_readings() == 2
    assert storage.count_alerts() == 1
    assert storage.get_alerts()[0].kind == "high_temperature"
    assert storage.get_readings("R1")[1].temperature == 85


def test_monitor_works_without_storage():
    fleet = Fleet()
    fleet.add_robot("R1")
    monitor = Monitor(fleet)
    monitor.report("R1", temperature=85, battery_level=80)
    assert len(monitor.history) == 1
