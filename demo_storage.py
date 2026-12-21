"""Demo: simulate a fleet, save everything to SQLite, then load it back."""
from pathlib import Path

from robowatch.alerts import Monitor
from robowatch.logging_setup import setup_logging, shutdown_logging
from robowatch.models import Fleet
from robowatch.simulation import run_simulation
from robowatch.storage import Storage

DB_PATH = "data/robowatch.db"
LOG_PATH = "data/robowatch.log"


def main():
    Path(DB_PATH).unlink(missing_ok=True)   # start fresh each run
    Path(LOG_PATH).unlink(missing_ok=True)
    setup_logging(LOG_PATH)                 # technical log goes to a file

    storage = Storage(DB_PATH)
    monitor = Monitor(Fleet(), storage)
    for label in ["R1", "R2", "R3", "R4"]:
        monitor.add_robot(label, actor="demo")

    faults = {
        ("R1", 20): {"temperature": 68.0},
        ("R3", 25): {"temperature": 92.0},
        ("R2", 35): {"temperature": 74.0},
    }
    with storage.transaction():     # one commit for the whole run: faster
        run_simulation(monitor, rounds=50, faults=faults, seed=42)
    print(f"Saved {storage.count_readings()} readings and "
          f"{storage.count_alerts()} alerts to {DB_PATH}")

    entries = storage.get_activity()
    added = len(storage.get_activity(action="robot_added"))
    raised = len(storage.get_activity(action="alert_raised"))
    print(f"Activity log: {len(entries)} entries "
          f"({added} robot_added, {raised} alert_raised)")
    print("First 5 entries:")
    for entry in list(reversed(entries))[:5]:
        print(f"  {entry.actor:<6} | {entry.action:<12} | "
              f"{entry.details[:48]}")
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

    shutdown_logging()
    lines = Path(LOG_PATH).read_text(encoding="utf-8").splitlines()
    print(f"Technical log: {len(lines)} lines in {LOG_PATH}")


if __name__ == "__main__":
    main()
