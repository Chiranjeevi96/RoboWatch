import pytest

from robowatch.alerts import CRITICAL, WARNING, Monitor
from robowatch.auth import ROLE_ADMIN, AuthService
from robowatch.dashboard import (DEFAULT_DB_PATH, STATUS_CRITICAL,
                                 STATUS_NO_DATA, STATUS_OK, STATUS_WARNING,
                                 STATUSES, activity_rows, alert_rows, db_path,
                                 fleet_status, reading_series, robot_status,
                                 severity_name, status_counts, user_rows)
from robowatch.models import Fleet
from robowatch.storage import Storage


def make(*labels):
    """A database with a monitor and these robots (no readings yet)."""
    storage = Storage()
    monitor = Monitor(Fleet(), storage)
    for label in labels:
        monitor.add_robot(label)
    return storage, monitor


# --- one robot's status ----------------------------------------------------

def test_a_robot_without_readings_has_no_data():
    storage, _ = make("R1")
    row = robot_status(storage, "R1")
    assert row == {"Robot": "R1", "Status": STATUS_NO_DATA,
                   "Temperature (C)": None, "Battery (%)": None,
                   "Last reading": "", "Alerts": 0}


def test_a_healthy_robot_is_ok_and_shows_its_latest_reading():
    storage, monitor = make("R1")
    monitor.report("R1", 50.0, 90, "t1")
    monitor.report("R1", 55.5, 88, "t2")
    row = robot_status(storage, "R1")
    assert row["Status"] == STATUS_OK
    assert (row["Temperature (C)"], row["Battery (%)"]) == (55.5, 88)
    assert row["Last reading"] == "t2"


def test_a_warning_in_the_latest_reading_makes_the_robot_a_warning():
    storage, monitor = make("R1")
    monitor.report("R1", 55, 80, "t1")
    monitor.report("R1", 56, 15, "t2")          # battery at or below 20
    row = robot_status(storage, "R1")
    assert row["Status"] == STATUS_WARNING
    assert row["Alerts"] == 1


def test_the_worst_alert_decides_the_status():
    storage, monitor = make("R1")
    monitor.report("R1", 85, 15, "t1")          # critical heat + low battery
    assert robot_status(storage, "R1")["Status"] == STATUS_CRITICAL
    assert robot_status(storage, "R1")["Alerts"] == 2


def test_a_problem_that_has_passed_no_longer_colours_the_status():
    storage, monitor = make("R1")
    monitor.report("R1", 85, 80, "t1")          # critical
    monitor.report("R1", 55, 79, "t2")          # back to normal
    row = robot_status(storage, "R1")
    assert row["Status"] == STATUS_OK
    assert row["Alerts"] == 1                   # but the alert is still counted


def test_another_robots_alert_does_not_change_this_robots_status():
    storage, monitor = make("R1", "R2")
    monitor.report("R1", 92, 80, "t1")          # same timestamp for both
    monitor.report("R2", 55, 80, "t1")
    assert robot_status(storage, "R1")["Status"] == STATUS_CRITICAL
    assert robot_status(storage, "R2")["Status"] == STATUS_OK
    assert robot_status(storage, "R2")["Alerts"] == 0


def test_the_fleet_table_has_a_row_per_robot_sorted_by_label():
    storage, monitor = make("R2", "R1", "R3")
    monitor.report("R1", 55, 80, "t1")
    assert [row["Robot"] for row in fleet_status(storage)] == [
        "R1", "R2", "R3"]
    assert fleet_status(Storage()) == []


def test_status_counts_always_lists_every_status():
    assert status_counts([]) == dict.fromkeys(STATUSES, 0)
    rows = [{"Status": STATUS_OK}, {"Status": STATUS_OK},
            {"Status": STATUS_CRITICAL}]
    counts = status_counts(rows)
    assert counts[STATUS_OK] == 2
    assert counts[STATUS_CRITICAL] == 1
    assert counts[STATUS_WARNING] == 0 and counts[STATUS_NO_DATA] == 0


# --- alerts ----------------------------------------------------------------

@pytest.fixture
def alerts_db():
    storage, monitor = make("R1", "R2")
    monitor.report("R1", 55, 15, "t1")          # R1 warning (battery)
    monitor.report("R2", 92, 80, "t2")          # R2 critical (heat)
    monitor.report("R1", 85, 80, "t3")          # R1 critical (heat)
    return storage


def test_alert_rows_are_newest_first_with_readable_fields(alerts_db):
    rows = alert_rows(alerts_db)
    assert [row["Time"] for row in rows] == ["t3", "t2", "t1"]
    assert rows[0] == {"Time": "t3", "Robot": "R1", "Severity": "CRITICAL",
                       "Type": "high_temperature",
                       "Message": "temperature 85 C is at or above 80 C"}


def test_alert_rows_can_be_filtered_by_robot(alerts_db):
    rows = alert_rows(alerts_db, robot="R1")
    assert [row["Time"] for row in rows] == ["t3", "t1"]
    assert {row["Robot"] for row in rows} == {"R1"}


def test_alert_rows_can_be_filtered_by_severity(alerts_db):
    assert [r["Time"] for r in alert_rows(alerts_db, severity="CRITICAL")] \
        == ["t3", "t2"]
    assert [r["Time"] for r in alert_rows(alerts_db, severity="WARNING")] \
        == ["t1"]
    assert alert_rows(alerts_db, severity="NONSENSE") == []


def test_alert_rows_filters_combine_and_the_limit_applies_last(alerts_db):
    assert [r["Time"] for r in alert_rows(
        alerts_db, robot="R1", severity="CRITICAL")] == ["t3"]
    assert [r["Time"] for r in alert_rows(alerts_db, limit=2)] == ["t3", "t2"]
    assert alert_rows(alerts_db, limit=0) == []
    assert alert_rows(alerts_db, limit=-1) == []     # never a negative slice
    assert len(alert_rows(alerts_db, limit=None)) == 3
    # the limit counts alerts that passed the filter, not all alerts
    assert [r["Time"] for r in alert_rows(
        alerts_db, severity="WARNING", limit=1)] == ["t1"]


def test_severity_names():
    assert severity_name(CRITICAL) == "CRITICAL"
    assert severity_name(WARNING) == "WARNING"
    assert severity_name(99) == "UNKNOWN"


# --- activity, users, readings ---------------------------------------------

def test_activity_rows():
    storage = Storage()
    storage.log_activity("olive", "login", "from the lab", "2026-01-01 10:00:00")
    rows = activity_rows(storage.get_activity())
    assert rows == [{"Time (UTC)": "2026-01-01 10:00:00", "Who": "olive",
                     "Action": "login", "Details": "from the lab"}]


def test_user_rows_never_contain_a_password_hash():
    storage = Storage()
    auth = AuthService(storage)
    auth.register("admin", "admin-pass-2026", role=ROLE_ADMIN)
    auth.register("olive", "olive-pass-2026")
    storage.set_locked("olive", True)
    rows = user_rows(storage.list_users())
    assert [r["User"] for r in rows] == ["admin", "olive"]
    assert [r["Locked"] for r in rows] == ["No", "Yes"]
    assert [r["Role"] for r in rows] == ["admin", "operator"]
    assert "scrypt" not in str(rows)
    assert not any("hash" in key.lower() or "password" in key.lower()
                   for row in rows for key in row)


def test_reading_series_is_oldest_first_and_limited():
    storage, monitor = make("R1")
    for i in range(5):
        monitor.report("R1", 50 + i, 90 - i, f"t{i}")
    series = reading_series(storage, "R1", limit=3)
    assert [row["Time"] for row in series] == ["t2", "t3", "t4"]
    assert series[-1] == {"Time": "t4", "Temperature (C)": 54,
                          "Battery (%)": 86}
    assert len(reading_series(storage, "R1")) == 5


# --- where the database lives ----------------------------------------------

def test_the_database_path_can_be_set_with_an_environment_variable(
        monkeypatch):
    monkeypatch.setenv("ROBOWATCH_DB", "somewhere/else.db")
    assert db_path() == "somewhere/else.db"


def test_the_default_database_is_data_dashboard_db_in_the_project_folder(
        monkeypatch):
    monkeypatch.delenv("ROBOWATCH_DB", raising=False)
    assert db_path() == str(DEFAULT_DB_PATH)
    assert DEFAULT_DB_PATH.parts[-2:] == ("data", "dashboard.db")
    # the project folder is the one that holds the robowatch package
    assert (DEFAULT_DB_PATH.parent.parent / "robowatch").is_dir()
