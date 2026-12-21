"""Core RoboWatch classes: Reading, Robot and Fleet."""
import random
from datetime import datetime

from robowatch.errors import (DuplicateRobotError, InvalidReadingError,
                              NoReadingsError, UnknownRobotError)

TEMP_RANGE = (-50, 150)     # plausible sensor limits, in C
BATTERY_RANGE = (0, 100)    # percent


def _check_number(name, value, low, high):
    """Raise InvalidReadingError unless value is a real number in range."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidReadingError(f"{name} must be a number, got {value!r}")
    if not low <= value <= high:
        raise InvalidReadingError(
            f"{name} {value} is outside the range {low} to {high}")


class Reading:
    """One report from one robot at one moment."""

    def __init__(self, temperature, battery_level, timestamp):
        self.temperature = temperature
        self.battery_level = battery_level
        self.timestamp = timestamp

    def __str__(self):
        return (f"{self.timestamp} | temp: {self.temperature} C | "
                f"battery: {self.battery_level}%")


class Robot:
    """A robot that keeps its full history of readings."""

    def __init__(self, label):
        self.label = label
        self.readings = []

    def report_reading(self, temperature=None, battery_level=None,
                       timestamp=None):
        """Add a new reading to the history and return it.

        With no arguments the robot simulates its own sensors. Passing
        values lets other code (tests, the simulation) supply known data.
        Raises InvalidReadingError, and changes nothing, if a value is not
        a sensible number.
        """
        if temperature is None:
            temperature = round(random.uniform(20, 90), 1)
        if battery_level is None:
            battery_level = random.randint(0, 100)
        if timestamp is None:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _check_number("temperature", temperature, *TEMP_RANGE)
        _check_number("battery_level", battery_level, *BATTERY_RANGE)
        reading = Reading(temperature, battery_level, timestamp)
        self.readings.append(reading)
        return reading

    def current_status(self):
        """The newest reading. Raises NoReadingsError if there is none."""
        if not self.readings:
            raise NoReadingsError(f"robot {self.label!r} has not reported yet")
        return self.readings[-1]


class Fleet:
    """All robots in the factory, found by label."""

    def __init__(self):
        self.robots = {}

    def add_robot(self, label):
        """Add a new robot. Raises DuplicateRobotError if the label is taken."""
        if label in self.robots:
            raise DuplicateRobotError(f"robot {label!r} already exists")
        self.robots[label] = Robot(label)
        return self.robots[label]

    def get_robot(self, label):
        """Find a robot. Raises UnknownRobotError if there is none."""
        try:
            return self.robots[label]
        except KeyError:
            raise UnknownRobotError(f"no robot with label {label!r}") from None

    def current_status(self, label):
        return self.get_robot(label).current_status()

    def low_battery_robots(self, limit):
        low = []
        for label, robot in self.robots.items():
            if not robot.readings:
                continue    # a robot that has not reported cannot be judged
            if robot.current_status().battery_level < limit:
                low.append(label)
        return low
