import pytest

from robowatch.errors import (DuplicateRobotError, InvalidReadingError,
                              NoReadingsError, RoboWatchError,
                              UnknownRobotError)
from robowatch.models import Fleet, Robot


def test_all_errors_share_one_base_class():
    for error in (DuplicateRobotError, InvalidReadingError, NoReadingsError,
                  UnknownRobotError):
        assert issubclass(error, RoboWatchError)


def test_unknown_label_raises_a_clear_error():
    fleet = Fleet()
    fleet.add_robot("R1")
    with pytest.raises(UnknownRobotError, match="R9"):
        fleet.get_robot("R9")
    with pytest.raises(UnknownRobotError):
        fleet.current_status("R9")


def test_robot_with_no_readings_raises_a_clear_error():
    robot = Robot("R1")
    with pytest.raises(NoReadingsError, match="R1"):
        robot.current_status()
    fleet = Fleet()
    fleet.add_robot("R2")
    with pytest.raises(NoReadingsError):
        fleet.current_status("R2")


def test_low_battery_skips_robots_that_have_not_reported():
    fleet = Fleet()
    fleet.add_robot("R1")
    fleet.add_robot("R2")
    fleet.robots["R2"].report_reading(temperature=50, battery_level=5)
    assert fleet.low_battery_robots(30) == ["R2"]


def test_adding_a_duplicate_robot_keeps_the_original():
    fleet = Fleet()
    fleet.add_robot("R1")
    fleet.robots["R1"].report_reading(temperature=50, battery_level=80)
    with pytest.raises(DuplicateRobotError):
        fleet.add_robot("R1")
    assert len(fleet.robots["R1"].readings) == 1


@pytest.mark.parametrize("temperature", ["hot", True, 500, -80,
                                         float("nan")])
def test_bad_temperature_is_rejected_and_nothing_is_stored(temperature):
    robot = Robot("R1")
    with pytest.raises(InvalidReadingError):
        robot.report_reading(temperature=temperature, battery_level=50)
    assert robot.readings == []


@pytest.mark.parametrize("battery", ["full", False, 101, -1])
def test_bad_battery_is_rejected_and_nothing_is_stored(battery):
    robot = Robot("R1")
    with pytest.raises(InvalidReadingError):
        robot.report_reading(temperature=50, battery_level=battery)
    assert robot.readings == []


def test_values_on_the_edge_of_the_range_are_accepted():
    robot = Robot("R1")
    robot.report_reading(temperature=-50, battery_level=0)
    robot.report_reading(temperature=150, battery_level=100)
    robot.report_reading(temperature=55.5, battery_level=55.5)
    assert len(robot.readings) == 3
