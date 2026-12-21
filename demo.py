"""Small demo: simulate a fleet and ask it two questions."""
import random

from robowatch.models import Fleet


def main():
    random.seed(42)  # same seed, same "random" readings every run
    fleet = Fleet()
    for label in ["R1", "R2", "R3", "R4"]:
        fleet.add_robot(label)

    for _ in range(3):  # three rounds of reports
        for robot in fleet.robots.values():
            robot.report_reading()

    print(fleet.current_status("R2"))
    limit = 50
    print(f"Low battery (<{limit}):", fleet.low_battery_robots(limit))


if __name__ == "__main__":
    main()
