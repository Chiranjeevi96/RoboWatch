   # RoboWatch: robot fleet health monitor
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

    def report_reading(self):
        temperature = round(random.uniform(20, 90), 1)
        battery_level = random.randint(0, 100)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.readings.append(Reading(temperature, battery_level, timestamp))

    def current_status(self):
        return self.readings[-1]

class Fleet:
    """All robots in the factory, found by label."""

    def __init__(self):
        self.robots ={}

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

if __name__ == "__main__":
    random.seed(42)
    fleet = Fleet()
    for label in ["R1", "R2", "R3", "R4"]:
        fleet.add_robot(label)

    for _ in range(3):  # three rounds of reports
        for robot in fleet.robots.values():
            robot.report_reading()

    print(fleet.current_status("R2"))
    limit = 50
    print(f"Low battery (<{limit}):", fleet.low_battery_robots(limit))
    
