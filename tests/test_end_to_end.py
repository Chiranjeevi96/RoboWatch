"""One test that walks the whole product, from a robot report to the screen.

The unit tests check each part alone. This one checks that the parts fit
together: simulate -> alerts -> database -> restart -> login -> permissions
-> what the dashboard would show.
"""
import pytest

from robowatch.access import VIEW_ALERTS, VIEW_FLEET, AccessControl
from robowatch.alerts import Monitor
from robowatch.auth import ROLE_ADMIN, AuthService
from robowatch.dashboard import (STATUS_CRITICAL, STATUS_OK, alert_rows,
                                 fleet_status, status_counts)
from robowatch.errors import AuthenticationError, PermissionDeniedError
from robowatch.models import Fleet
from robowatch.simulation import run_simulation
from robowatch.storage import Storage


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "end_to_end.db")


def test_a_fleet_run_survives_a_restart_and_reaches_the_dashboard(db_path):
    # 1. A monitor with a database watches three robots.
    storage = Storage(db_path)
    monitor = Monitor(Fleet(), storage)
    for label in ["R1", "R2", "R3"]:
        monitor.add_robot(label, actor="test")
    # R3 overheated early in the run and recovered; R2 is hot right now.
    faults = {("R3", 10): {"temperature": 95.0},
              ("R2", 39): {"temperature": 95.0}}
    run_simulation(monitor, rounds=40, faults=faults, seed=3)
    saved_alerts = storage.count_alerts()
    assert saved_alerts >= 1
    storage.close()

    # 2. The program "restarts": everything is read back from the file.
    storage = Storage(db_path)
    try:
        assert sorted(storage.load_fleet().robots) == ["R1", "R2", "R3"]
        assert storage.count_readings() == 3 * 40
        assert storage.count_alerts() == saved_alerts

        # 3. People: the first admin, then an operator created by the admin.
        auth = AuthService(storage)
        access = AccessControl(auth)
        auth.register("admin", "admin-pass-2026", role=ROLE_ADMIN)
        admin = auth.login("admin", "admin-pass-2026")
        access.register_user(admin, "olive", "olive-pass-2026")
        olive = auth.login("olive", "olive-pass-2026")
        with pytest.raises(AuthenticationError):
            auth.login("olive", "not-her-password")

        # 4. An operator may look, but may not read the audit trail.
        access.require(olive, VIEW_FLEET)
        access.require(olive, VIEW_ALERTS)
        with pytest.raises(PermissionDeniedError):
            access.view_activity(olive)
        assert len(access.view_activity(admin)) > 0

        # 5. What the dashboard shows matches what happened.
        rows = {row["Robot"]: row for row in fleet_status(storage)}
        assert rows["R2"]["Status"] == STATUS_CRITICAL
        assert rows["R3"]["Status"] == STATUS_OK     # recovered since then
        counts = status_counts(fleet_status(storage))
        assert counts[STATUS_CRITICAL] == 1
        assert sum(counts.values()) == 3
        # An old alert stays in the history even after the robot recovers.
        r3_alerts = alert_rows(storage, robot="R3", severity="CRITICAL")
        assert len(r3_alerts) == 1
        assert r3_alerts[0]["Type"] == "high_temperature"
    finally:
        storage.close()
