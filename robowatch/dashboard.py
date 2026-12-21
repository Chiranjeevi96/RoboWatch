"""Turn stored RoboWatch data into plain rows for the dashboard to show.

This is kept apart from app.py (the Streamlit screen) on purpose: plain
functions that take data and return rows are easy to test without a browser.
"""
import os
from pathlib import Path

from robowatch.alerts import CRITICAL, WARNING

STATUS_OK = "OK"
STATUS_WARNING = "WARNING"
STATUS_CRITICAL = "CRITICAL"
STATUS_NO_DATA = "NO DATA"
STATUSES = (STATUS_OK, STATUS_WARNING, STATUS_CRITICAL, STATUS_NO_DATA)

SEVERITY_NAMES = {CRITICAL: STATUS_CRITICAL, WARNING: STATUS_WARNING}

# Where the database lives: data/dashboard.db next to app.py, unless the
# ROBOWATCH_DB environment variable says otherwise (the tests use that).
# (Not robowatch.db: demo_storage.py deletes and recreates that file.)
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "dashboard.db"


def db_path():
    """The database file the dashboard and seed_demo.py use."""
    return os.environ.get("ROBOWATCH_DB") or str(DEFAULT_DB_PATH)


def severity_name(severity):
    return SEVERITY_NAMES.get(severity, "UNKNOWN")


def robot_status(storage, label):
    """One table row describing a robot's latest reading.

    The status is the worst alert raised by the LATEST reading: an old
    problem that has passed does not keep a robot red forever. (Every
    alert stays in the alert list.)
    """
    latest = storage.get_readings(label, limit=1)
    alerts = storage.get_alerts(label)
    row = {"Robot": label, "Status": STATUS_NO_DATA,
           "Temperature (C)": None, "Battery (%)": None,
           "Last reading": "", "Alerts": len(alerts)}
    if not latest:
        return row
    reading = latest[0]
    worst = max((alert.severity for alert in alerts
                 if alert.timestamp == reading.timestamp), default=None)
    row["Status"] = SEVERITY_NAMES.get(worst, STATUS_OK)
    row["Temperature (C)"] = reading.temperature
    row["Battery (%)"] = reading.battery_level
    row["Last reading"] = reading.timestamp
    return row


def fleet_status(storage):
    """A row for every robot, sorted by label."""
    return [robot_status(storage, label) for label in storage.robot_labels()]


def status_counts(rows):
    """How many robots have each status (every status is always present)."""
    counts = dict.fromkeys(STATUSES, 0)
    for row in rows:
        counts[row["Status"]] += 1
    return counts


def alert_rows(storage, robot=None, severity=None, limit=200):
    """Saved alerts as rows, newest first.

    `severity` is a name such as "CRITICAL" (None = all). `limit` is the
    most rows to return (None = no limit).
    """
    alerts = storage.get_alerts(robot)
    if severity is not None:
        alerts = [a for a in alerts if severity_name(a.severity) == severity]
    if limit is not None:
        alerts = alerts[:max(limit, 0)]
    return [{"Time": a.timestamp, "Robot": a.robot_label,
             "Severity": severity_name(a.severity), "Type": a.kind,
             "Message": a.message} for a in alerts]


def activity_rows(entries):
    return [{"Time (UTC)": e.timestamp, "Who": e.actor, "Action": e.action,
             "Details": e.details} for e in entries]


def user_rows(users):
    """Users as rows. A User never carries a password hash, so none can
    leak into the table."""
    return [{"User": u.username, "Role": u.role,
             "Locked": "Yes" if u.locked else "No",
             "Failed logins": u.failed_logins,
             "Created (UTC)": u.created_at} for u in users]


def reading_series(storage, label, limit=100):
    """The most recent readings of one robot, oldest first, as rows."""
    return [{"Time": r.timestamp, "Temperature (C)": r.temperature,
             "Battery (%)": r.battery_level}
            for r in storage.get_readings(label, limit=limit)]
