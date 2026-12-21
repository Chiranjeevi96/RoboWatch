"""Every demo script must keep running and keep telling the same story.

Each demo is run from an empty temporary folder, so the files it writes
(data/robowatch.db and so on) never touch the real project folder.
"""
import pytest

import demo
import demo_access
import demo_alerts
import demo_auth
import demo_ml
import demo_storage
from robowatch.logging_setup import shutdown_logging


@pytest.fixture
def run_demo(tmp_path, monkeypatch, capsys):
    """Run a demo's main() in an empty folder and return what it printed."""
    monkeypatch.chdir(tmp_path)

    def run(module):
        module.main()
        return capsys.readouterr().out

    yield run
    shutdown_logging()      # let go of the log file before the folder goes


def test_the_first_demo_shows_a_status_and_the_low_battery_robots(run_demo):
    output = run_demo(demo)
    assert "temp:" in output and "battery:" in output
    assert "Low battery (<50):" in output


def test_the_alerts_demo_lists_six_alerts_most_urgent_first(run_demo):
    lines = run_demo(demo_alerts).splitlines()
    assert lines[0] == "6 alerts raised. Most urgent first:"
    assert lines[1].startswith("[CRITICAL] R3")
    assert all(line.startswith("[WARNING]") for line in lines[2:])
    assert len(lines) == 7


def test_the_storage_demo_saves_and_reloads_a_whole_run(run_demo, tmp_path):
    output = run_demo(demo_storage)
    assert "Saved 200 readings and 6 alerts to data/robowatch.db" in output
    assert "Activity log: 10 entries (4 robot_added, 6 alert_raised)" in output
    assert "Loaded robots: R1, R2, R3, R4" in output
    assert (tmp_path / "data" / "robowatch.db").exists()
    assert (tmp_path / "data" / "robowatch.log").exists()


def test_the_storage_demo_can_be_run_twice(run_demo):
    first = run_demo(demo_storage)
    second = run_demo(demo_storage)
    assert first == second      # it starts from a clean slate each time


def test_the_auth_demo_locks_alice_after_five_wrong_passwords(run_demo):
    output = run_demo(demo_auth)
    assert "login 'alice': OK (role: operator)" in output
    assert output.count("login 'alice': refused") == 4
    assert "login 'alice': LOCKED - Too many wrong passwords" in output
    assert "login 'alice': LOCKED - This account is locked" in output
    assert "login 'admin': OK (role: admin)" in output


def test_the_auth_demo_gives_the_same_message_for_unknown_users(run_demo):
    output = run_demo(demo_auth)
    wrong_password = "login 'alice': refused - Wrong username or password."
    unknown_user = "login 'nobody': refused - Wrong username or password."
    assert wrong_password in output
    assert unknown_user in output


def test_the_access_demo_refuses_what_an_operator_may_not_do(run_demo):
    output = run_demo(demo_access)
    assert "allowed : look at the fleet" in output
    assert "REFUSED : add robot R1" in output
    assert "REFUSED : create a user" in output
    assert "REFUSED : read the audit trail" in output
    assert "REFUSED : demote himself, the last admin" in output


def test_the_access_demo_shows_the_activity_log_cannot_be_rewritten(run_demo):
    output = run_demo(demo_access)
    assert output.count("the activity log is append-only") == 2
    assert "blocked : UPDATE activity_log" in output
    assert "blocked : DELETE FROM activity_log" in output


def test_the_ml_demo_finds_unusual_patterns_the_rules_miss(run_demo):
    output = run_demo(demo_ml)
    assert "Model trained on 3920 healthy readings." in output
    assert "4 alerts raised:" in output
    assert output.count("unusual pattern:") == 2
    assert "[CRITICAL] R2" in output
