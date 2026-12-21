"""Create demo data for the dashboard: a simulated fleet with a few faults.

    python seed_demo.py            # create the demo data
    python seed_demo.py --fresh    # delete the old database first

The model learns from 20 healthy simulated runs first, so the alerts it
raises (kind "unusual_pattern") appear next to the rule-based ones.
No users are created here: the dashboard asks you to create the first
administrator the first time you open it.
"""
import argparse
from pathlib import Path

from robowatch.alerts import Monitor
from robowatch.dashboard import db_path
from robowatch.logging_setup import setup_logging, shutdown_logging
from robowatch.ml import AnomalyModel
from robowatch.models import Fleet
from robowatch.simulation import run_simulation
from robowatch.storage import Storage

LABELS = ["R1", "R2", "R3", "R4"]
ACTOR = "seed_demo"
FAULTS = {
    # R3 had a bit warm AND a sharp battery drop earlier: each value is fine
    # alone, only the model sees the combination (already over by the end)
    ("R3", 30): {"temperature": 62.0, "battery_level": 43},
    # in the very last round R1's battery suddenly falls 20 points, at a
    # healthy level (only the model sees it) ...
    ("R1", 39): {"battery_level": 30},
    # ... and R2 is clearly overheating (the fixed rules catch it)
    ("R2", 39): {"temperature": 92.0},
}


def train_model():
    """Train the anomaly model on 20 healthy simulated runs."""
    histories = []
    for seed in range(1, 21):
        fleet = Fleet()
        for label in LABELS:
            fleet.add_robot(label)
        run_simulation(Monitor(fleet), rounds=50, seed=seed)
        histories.extend(robot.readings for robot in fleet.robots.values())
    model = AnomalyModel()
    model.fit(histories)
    return model


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--fresh", action="store_true",
                        help="delete the existing database first")
    args = parser.parse_args(argv)

    path = db_path()
    if args.fresh:
        Path(path).unlink(missing_ok=True)
    setup_logging(str(Path(path).with_suffix(".log")))
    storage = Storage(path)
    try:
        if storage.robot_labels():
            print(f"{path} already has data. Run again with --fresh to "
                  f"start over (this also removes its users).")
            return 1
        monitor = Monitor(Fleet(), storage, train_model())
        for label in LABELS:
            monitor.add_robot(label, actor=ACTOR)
        run_simulation(monitor, rounds=40, faults=FAULTS, seed=7)
        from_model = sum(1 for alert in monitor.history
                         if alert.kind == "unusual_pattern")
        print(f"Demo data created in {path}")
        print(f"  {len(LABELS)} robots, {storage.count_readings()} readings, "
              f"{storage.count_alerts()} alerts "
              f"({from_model} found by the model)")
        print("Start the dashboard with:  streamlit run app.py")
        return 0
    finally:
        storage.close()
        shutdown_logging()


if __name__ == "__main__":
    raise SystemExit(main())
