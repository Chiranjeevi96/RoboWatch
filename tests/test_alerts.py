from robowatch.alerts import (CRITICAL, WARNING, Alert, AlertQueue, Monitor,
                              check_reading, z_score)
from robowatch.models import Fleet, Reading

STEADY = [53, 55, 57, 54, 56, 55, 53, 57, 55, 56, 54, 55, 56, 54, 55]


def make_reading(temperature=55, battery_level=80):
    return Reading(temperature, battery_level, "2026-01-01 08:00:00")


def test_healthy_reading_raises_no_alerts():
    assert check_reading("R1", make_reading(55, 80)) == []


def test_high_temperature_levels_and_boundaries():
    assert check_reading("R1", make_reading(69.9)) == []
    warning = check_reading("R1", make_reading(70))
    critical = check_reading("R1", make_reading(80))
    assert warning[0].kind == "high_temperature"
    assert warning[0].severity == WARNING
    assert critical[0].severity == CRITICAL


def test_low_battery_levels_and_boundaries():
    assert check_reading("R1", make_reading(55, 21)) == []
    warning = check_reading("R1", make_reading(55, 20))
    critical = check_reading("R1", make_reading(55, 10))
    assert warning[0].kind == "low_battery"
    assert warning[0].severity == WARNING
    assert critical[0].severity == CRITICAL


def test_one_reading_can_raise_two_alerts():
    kinds = [a.kind for a in check_reading("R1", make_reading(85, 5))]
    assert kinds == ["high_temperature", "low_battery"]


def test_z_score_for_a_known_history():
    history = [50, 52, 54, 56, 58] * 3          # mean 54, spread 2.93
    assert z_score(54, history) == 0
    assert round(z_score(60, history), 2) == 2.05
    assert round(z_score(48, history), 2) == -2.05


def test_z_score_is_none_without_enough_history():
    assert z_score(66, [50, 52, 54]) is None


def test_z_score_is_none_when_there_is_no_variation():
    assert z_score(66, [55] * 20) is None


def test_unusual_temperature_alert_below_the_fixed_limits():
    alerts = check_reading("R1", make_reading(66, 80), STEADY)
    assert [a.kind for a in alerts] == ["unusual_temperature"]


def test_normal_temperature_is_not_unusual():
    assert check_reading("R1", make_reading(56, 80), STEADY) == []


def test_queue_gives_most_severe_first():
    queue = AlertQueue()
    queue.push(Alert("R1", "a", WARNING, "first warning", "t1"))
    queue.push(Alert("R2", "b", CRITICAL, "the critical one", "t2"))
    queue.push(Alert("R3", "c", WARNING, "second warning", "t3"))
    assert queue.pop().message == "the critical one"


def test_queue_ties_come_out_oldest_first():
    queue = AlertQueue()
    queue.push(Alert("R1", "a", WARNING, "older", "t1"))
    queue.push(Alert("R2", "b", WARNING, "newer", "t2"))
    assert queue.pop().message == "older"
    assert queue.pop().message == "newer"


def test_empty_queue_returns_none():
    queue = AlertQueue()
    assert queue.pop() is None
    assert queue.peek() is None
    assert len(queue) == 0


def test_peek_does_not_remove():
    queue = AlertQueue()
    queue.push(Alert("R1", "a", WARNING, "x", "t1"))
    assert queue.peek() is not None
    assert len(queue) == 1


def make_monitor():
    fleet = Fleet()
    fleet.add_robot("R1")
    return Monitor(fleet)


def test_monitor_queues_and_records_alerts():
    monitor = make_monitor()
    alerts = monitor.report("R1", temperature=85, battery_level=50)
    assert len(alerts) == 1
    assert len(monitor.queue) == 1
    assert len(monitor.history) == 1
    assert monitor.fleet.robots["R1"].current_status().temperature == 85


def test_monitor_compares_new_reading_with_earlier_ones():
    monitor = make_monitor()
    for temperature in STEADY:
        monitor.report("R1", temperature=temperature, battery_level=80)
    assert len(monitor.history) == 0
    alerts = monitor.report("R1", temperature=66, battery_level=80)
    assert [a.kind for a in alerts] == ["unusual_temperature"]
