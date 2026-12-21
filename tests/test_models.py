import random

from robowatch.models import Fleet, Robot


def test_new_robot_has_no_readings():
    robot = Robot("R1")
    assert robot.label == "R1"
    assert robot.readings == []


def test_report_reading_with_given_values():
    robot = Robot("R1")
    robot.report_reading(temperature=40.5, battery_level=80,
                         timestamp="2026-01-01 10:00:00")
    reading = robot.readings[0]
    assert reading.temperature == 40.5
    assert reading.battery_level == 80
    assert reading.timestamp == "2026-01-01 10:00:00"


def test_simulated_reading_stays_in_range():
    random.seed(1)
    robot = Robot("R1")
    for _ in range(200):
        robot.report_reading()
    for reading in robot.readings:
        assert 20 <= reading.temperature <= 90
        assert 0 <= reading.battery_level <= 100


def test_current_status_is_the_newest_reading():
    robot = Robot("R1")
    robot.report_reading(temperature=40, battery_level=90)
    robot.report_reading(temperature=41, battery_level=85)
    assert robot.current_status().battery_level == 85
    assert len(robot.readings) == 2


def test_same_seed_gives_same_readings():
    def run():
        random.seed(42)
        robot = Robot("R1")
        robot.report_reading()
        robot.report_reading()
        return [(r.temperature, r.battery_level) for r in robot.readings]

    assert run() == run()


def test_fleet_finds_robot_by_label():
    fleet = Fleet()
    fleet.add_robot("R1")
    fleet.add_robot("R2")
    fleet.robots["R2"].report_reading(temperature=50, battery_level=70)
    assert fleet.current_status("R2").battery_level == 70


def test_low_battery_robots_uses_the_limit():
    fleet = Fleet()
    for label, battery in [("R1", 10), ("R2", 60), ("R3", 25)]:
        fleet.add_robot(label)
        fleet.robots[label].report_reading(temperature=50,
                                           battery_level=battery)
    assert fleet.low_battery_robots(30) == ["R1", "R3"]
    assert fleet.low_battery_robots(5) == []
    assert fleet.low_battery_robots(100) == ["R1", "R2", "R3"]
