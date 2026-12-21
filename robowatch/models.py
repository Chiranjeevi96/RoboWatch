"""Core RoboWatch classes: Reading, Robot and Fleet."""
import random
from datetime import datetime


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
        """
        if temperature is None:
            temperature = round(random.uniform(20, 90), 1)
        if battery_level is None:
            battery_level = random.randint(0, 100)
        if timestamp is None:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        reading = Reading(temperature, battery_level, timestamp)
        self.readings.append(reading)
        return reading

    def current_status(self):
        return self.readings[-1]


class Fleet:
    """All robots in the factory, found by label."""

    def __init__(self):
        self.robots = {}

    def add_robot(self, label):
        self.robots[label] = Robot(label)

    def current_status(self, label):
        return self.robots[label].current_status()

    def low_battery_robots(self, limit):
        low = []
        for label, robot in self.robots.items():
            if robot.current_status().battery_level < limit:
                low.append(label)
        return low
