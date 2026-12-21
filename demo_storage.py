"""Demo: simulate a fleet, save everything to SQLite, then load it back."""
from pathlib import Path

from robowatch.alerts import Monitor
from robowatch.models import Fleet
from robowatch.simulation import run_simulation
from robowatch.storage import Storage

DB_PATH = "data/robowatch.db"


def main():
    Path(DB_PATH).unlink(missing_ok=True)   # start fresh each run

    storage = Storage(DB_PATH)
    fleet = Fleet()
    for label in ["R1", "R2", "R3", "R4"]:
        fleet.add_robot(label)
    monitor = Monitor(fleet, storage)

    faults = {
        ("R1", 20): {"temperature": 68.0},
        ("R3", 25): {"temperature": 92.0},
        ("R2", 35): {"temperature": 74.0},
    }
    with storage.transaction():     # one commit for the whole run: faster
        run_simulation(monitor, rounds=50, faults=faults, seed=42)
    print(f"Saved {storage.count_readings()} readings and "
          f"{storage.count_alerts()} alerts to {DB_PATH}")
    storage.close()

    # Open the file again, as if the program had been restarted.
    storage = Storage(DB_PATH)
    fleet = storage.load_fleet()
    print("Loaded robots:", ", ".join(sorted(fleet.robots)))
    print("R3 latest:", fleet.current_status("R3"))
    print("Most recent alerts:")
    for alert in storage.get_alerts(limit=3):
        print(" ", alert)
    storage.close()


if __name__ == "__main__":
    main()
