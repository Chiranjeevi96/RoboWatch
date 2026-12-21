"""Demo: simulate a fleet with a few faults and show the most urgent alerts."""
from robowatch.alerts import Monitor
from robowatch.models import Fleet
from robowatch.simulation import run_simulation


def main():
    fleet = Fleet()
    for label in ["R1", "R2", "R3", "R4"]:
        fleet.add_robot(label)
    monitor = Monitor(fleet)

    faults = {
        ("R1", 20): {"temperature": 68.0},  # odd for R1, under the fixed limits
        ("R3", 25): {"temperature": 92.0},  # overheating
        ("R2", 35): {"temperature": 74.0},  # running hot
    }
    run_simulation(monitor, rounds=50, faults=faults, seed=42)

    print(f"{len(monitor.history)} alerts raised. Most urgent first:")
    for _ in range(8):
        alert = monitor.queue.pop()
        if alert is None:
            break
        print(alert)


if __name__ == "__main__":
    main()
