"""Demo: teach a model what 'healthy' looks like, then let it watch a fleet.

Step 1: simulate many healthy runs and train the anomaly model on them.
Step 2: simulate a new run with three faults and watch what raises alerts.
"""
from robowatch.alerts import Monitor
from robowatch.ml import AnomalyModel
from robowatch.models import Fleet
from robowatch.simulation import run_simulation

LABELS = ["R1", "R2", "R3", "R4"]


def new_fleet():
    fleet = Fleet()
    for label in LABELS:
        fleet.add_robot(label)
    return fleet


def train_model():
    """Train on 20 healthy simulated runs (seeds 1 to 20)."""
    histories = []
    for seed in range(1, 21):
        fleet = new_fleet()
        run_simulation(Monitor(fleet), rounds=50, seed=seed)
        histories.extend(robot.readings for robot in fleet.robots.values())
    model = AnomalyModel()
    model.fit(histories)
    return model


def main():
    model = train_model()
    print(f"Model trained on {model.rows_used} healthy readings.")

    fleet = new_fleet()
    monitor = Monitor(fleet, model=model)
    faults = {
        # battery suddenly 19 points lower: still a healthy level, so no rule fires
        ("R1", 12): {"battery_level": 62},
        # slightly warm AND a sharp battery drop: each value is fine alone
        ("R3", 22): {"temperature": 62.0, "battery_level": 66},
        # clearly overheating: the rules catch it, the model stays quiet
        ("R2", 30): {"temperature": 92.0},
    }
    run_simulation(monitor, rounds=36, faults=faults, seed=42)

    print(f"{len(monitor.history)} alerts raised:")
    for alert in monitor.history:
        print(alert)


if __name__ == "__main__":
    main()
