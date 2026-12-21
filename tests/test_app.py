"""Tests for the Streamlit screens, run without a browser.

Streamlit's AppTest runs app.py in memory, lets the test type into the
widgets and click the buttons, and then look at what the page shows.
"""
from contextlib import contextmanager
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from robowatch.access import AccessControl
from robowatch.alerts import Monitor
from robowatch.auth import ROLE_ADMIN, AuthService
from robowatch.errors import PermissionDeniedError
from robowatch.logging_setup import shutdown_logging
from robowatch.models import Fleet
from robowatch.storage import Storage

APP = Path(__file__).resolve().parent.parent / "app.py"
ADMIN_PASSWORD = "admin-pass-2026"
OLIVE_PASSWORD = "olive-pass-2026"
ALL_PAGES = ["Fleet", "Alerts", "Activity log", "Users"]


# --- helpers ---------------------------------------------------------------

@pytest.fixture
def db(tmp_path, monkeypatch):
    """An empty database path; the app is pointed at it."""
    path = tmp_path / "data" / "test.db"
    monkeypatch.setenv("ROBOWATCH_DB", str(path))
    yield path
    shutdown_logging()


@contextmanager
def open_db(path):
    storage = Storage(str(path))
    try:
        yield storage
    finally:
        storage.close()


@pytest.fixture
def users(db):
    """The database with an admin and an operator (olive)."""
    with open_db(db) as storage:
        auth = AuthService(storage)
        auth.register("admin", ADMIN_PASSWORD, role=ROLE_ADMIN)
        auth.register("olive", OLIVE_PASSWORD)
    return db


@pytest.fixture
def fleet(users):
    """Users plus three robots: R1 has a warning, R2 a critical alert, R3
    is fine (all in the latest reading)."""
    with open_db(users) as storage:
        monitor = Monitor(Fleet(), storage)
        for label in ("R1", "R2", "R3"):
            monitor.add_robot(label)
            monitor.report(label, 55, 80, "t1")
        monitor.report("R1", 56, 15, "t2")       # battery 15: warning
        monitor.report("R2", 92.0, 79, "t2")     # 92 C: critical
        monitor.report("R3", 56, 79, "t2")
    return users


def start(username=None):
    """Open the app (already signed in as `username`, if given)."""
    at = AppTest.from_file(str(APP), default_timeout=30)
    if username:
        at.session_state["username"] = username
    return at.run()


def sign_in(at, username, password):
    at.text_input(key="login_user").input(username)
    at.text_input(key="login_pw").input(password)
    return at.button(key="login_submit").click().run()


def open_page(at, title):
    at.sidebar.radio[0].set_value(title)
    return at.run()


def errors(at):
    return [element.value for element in at.error]


def successes(at):
    return [element.value for element in at.success]


def pages(at):
    return list(at.sidebar.radio[0].options)


def titles(at):
    return [element.value for element in at.title]


# --- first run -------------------------------------------------------------

def test_app_py_sits_next_to_the_robowatch_folder():
    assert (APP.parent / "robowatch").is_dir()


def test_first_run_asks_for_an_administrator(db):
    at = start()
    assert not at.exception
    assert titles(at) == ["RoboWatch - first-time setup"]


def fill_setup(at, username, password, again):
    at.text_input(key="setup_user").input(username)
    at.text_input(key="setup_pw").input(password)
    at.text_input(key="setup_pw2").input(again)
    return at.button(key="setup_submit").click().run()


def test_first_run_rejects_two_different_passwords(db):
    at = fill_setup(start(), "admin", ADMIN_PASSWORD, "something-else-1")
    assert errors(at) == ["The two passwords are different."]
    with open_db(db) as storage:
        assert storage.list_users() == []


def test_first_run_rejects_a_weak_password(db):
    at = fill_setup(start(), "admin", "short", "short")
    assert errors(at) == ["Password must be at least 8 characters"]
    with open_db(db) as storage:
        assert storage.list_users() == []


def test_first_run_creates_the_administrator_and_then_shows_the_login(db):
    at = fill_setup(start(), "admin", ADMIN_PASSWORD, ADMIN_PASSWORD)
    assert titles(at) == ["RoboWatch"]
    assert successes(at) == ["Administrator created. Please sign in."]
    with open_db(db) as storage:
        assert [(u.username, u.role) for u in storage.list_users()] == [
            ("admin", "admin")]
    at = sign_in(at, "admin", ADMIN_PASSWORD)
    assert pages(at) == ALL_PAGES


def test_the_setup_page_is_gone_once_a_user_exists(users):
    at = start()
    assert titles(at) == ["RoboWatch"]
    assert at.text_input(key="login_user")


# --- login -----------------------------------------------------------------

def test_a_correct_login_opens_the_dashboard(users):
    at = sign_in(start(), "admin", ADMIN_PASSWORD)
    assert not at.exception and not at.error
    assert at.session_state["username"] == "admin"
    assert [h.value for h in at.header] == ["Fleet status"]
    assert any("Signed in as **admin** (admin)" in m.value
               for m in at.sidebar.markdown)
    with open_db(users) as storage:
        assert [e.actor for e in storage.get_activity(action="login")] == [
            "admin"]


def test_the_username_may_be_typed_in_any_letter_case(users):
    at = sign_in(start(), "ADMIN", ADMIN_PASSWORD)
    assert at.session_state["username"] == "admin"


def test_a_wrong_password_and_an_unknown_user_get_the_same_message(users):
    wrong = sign_in(start(), "olive", "wrong-password-1")
    unknown = sign_in(start(), "nobody", "wrong-password-1")
    assert errors(wrong) == errors(unknown) == ["Wrong username or password."]
    assert "username" not in wrong.session_state
    assert "username" not in unknown.session_state


def test_five_wrong_passwords_lock_the_account(users):
    at = start()
    for _ in range(4):
        sign_in(at, "olive", "wrong-password-1")
        assert errors(at) == ["Wrong username or password."]
    sign_in(at, "olive", "wrong-password-1")
    assert "locked" in errors(at)[0]
    sign_in(at, "olive", OLIVE_PASSWORD)            # even the right password
    assert "locked" in errors(at)[0]
    assert "username" not in at.session_state


def test_sign_out_returns_to_the_login_page(users):
    at = start("admin")
    at = at.sidebar.button(key="logout").click().run()
    assert titles(at) == ["RoboWatch"]
    assert "username" not in at.session_state


def test_a_session_for_a_user_that_does_not_exist_is_not_signed_in(users):
    at = start("ghost")
    assert titles(at) == ["RoboWatch"]
    assert "username" not in at.session_state


def test_the_technical_log_is_written_beside_the_database(users):
    sign_in(start(), "admin", ADMIN_PASSWORD)
    log_text = users.with_suffix(".log").read_text(encoding="utf-8")
    assert "User admin logged in" in log_text


# --- who sees which pages --------------------------------------------------

def test_an_operator_sees_only_the_fleet_and_alerts_pages(users):
    assert pages(start("olive")) == ["Fleet", "Alerts"]


def test_an_admin_sees_every_page(users):
    assert pages(start("admin")) == ALL_PAGES


def test_rights_follow_the_database_on_every_run(users):
    at = start("olive")
    assert pages(at) == ["Fleet", "Alerts"]
    with open_db(users) as storage:
        storage.set_role("olive", "admin")
    assert pages(at.run()) == ALL_PAGES
    with open_db(users) as storage:
        storage.set_role("olive", "operator")
    assert pages(at.run()) == ["Fleet", "Alerts"]


def test_a_locked_account_is_signed_out_at_once(users):
    at = start("olive")
    assert [h.value for h in at.header] == ["Fleet status"]
    with open_db(users) as storage:
        storage.set_locked("olive", True)
    at.run()
    assert titles(at) == ["RoboWatch"]
    assert "username" not in at.session_state


def test_a_refused_permission_shows_an_error_instead_of_the_page(
        fleet, monkeypatch):
    def refuse(self, user, permission):
        raise PermissionDeniedError(f"not allowed ({permission})")

    monkeypatch.setattr(AccessControl, "require", refuse)
    at = start("admin")
    assert errors(at) == ["not allowed (view_fleet)"]
    assert not at.dataframe and not at.exception


# --- fleet page ------------------------------------------------------------

def test_the_fleet_page_without_robots_explains_what_to_do(users):
    at = start("admin")
    assert "seed_demo.py" in at.info[0].value


def test_the_fleet_page_shows_a_status_per_robot(fleet):
    at = start("admin")
    table = at.dataframe[0].value
    assert dict(zip(table["Robot"], table["Status"])) == {
        "R1": "WARNING", "R2": "CRITICAL", "R3": "OK"}
    assert [(m.label, m.value) for m in at.metric] == [
        ("OK", "1"), ("WARNING", "1"), ("CRITICAL", "1"), ("NO DATA", "0")]


def test_the_fleet_page_draws_a_temperature_and_a_battery_chart(fleet):
    at = start("admin")
    assert len(at.get("vega_lite_chart")) == 2
    at.selectbox(key="trend_robot").select("R2").run()
    assert not at.exception
    assert len(at.get("vega_lite_chart")) == 2


# --- alerts page -----------------------------------------------------------

def test_the_alerts_page_lists_alerts_newest_first(fleet):
    at = open_page(start("olive"), "Alerts")      # operators may see alerts
    table = at.dataframe[0].value
    assert list(table["Robot"]) == ["R2", "R1"]
    assert list(table["Severity"]) == ["CRITICAL", "WARNING"]


def test_the_alerts_can_be_filtered_by_severity_and_robot(fleet):
    at = open_page(start("admin"), "Alerts")
    at.selectbox(key="alert_severity").select("CRITICAL").run()
    assert list(at.dataframe[0].value["Robot"]) == ["R2"]
    at.selectbox(key="alert_severity").select("All").run()
    at.selectbox(key="alert_robot").select("R1").run()
    assert list(at.dataframe[0].value["Severity"]) == ["WARNING"]
    at.selectbox(key="alert_robot").select("R3").run()
    assert [i.value for i in at.info] == ["No alerts match."]


# --- activity log page -----------------------------------------------------

def test_the_activity_log_shows_what_happened_and_can_be_filtered(fleet):
    at = open_page(start("admin"), "Activity log")
    assert not at.exception
    table = at.dataframe[0].value
    assert set(table["Action"]) == {"user_registered", "robot_added",
                                    "alert_raised"}
    assert len(table) == 7
    at.text_input(key="act_action").input("alert_raised").run()
    assert list(at.dataframe[0].value["Action"]) == ["alert_raised"] * 2
    at.text_input(key="act_actor").input("olive").run()
    assert [i.value for i in at.info] == ["No entries match."]


def test_the_activity_log_shows_at_most_the_chosen_number_of_entries(users):
    with open_db(users) as storage:
        for number in range(60):
            storage.log_activity("bot", "ping", str(number))
    at = open_page(start("admin"), "Activity log")
    assert len(at.dataframe[0].value) == 62         # 60 pings + 2 users
    at.selectbox(key="act_limit").select(50).run()
    table = at.dataframe[0].value
    assert len(table) == 50
    assert table["Details"].iloc[0] == "59"         # newest first


# --- users page ------------------------------------------------------------

def test_the_users_page_lists_users_without_password_hashes(users):
    at = open_page(start("admin"), "Users")
    table = at.dataframe[0].value
    assert list(table["User"]) == ["admin", "olive"]
    assert list(table.columns) == ["User", "Role", "Locked", "Failed logins",
                                   "Created (UTC)"]
    assert "scrypt" not in table.to_string()


def add_user(at, name, password, role="operator"):
    at.text_input(key="new_user_name").input(name)
    at.text_input(key="new_user_pw").input(password)
    at.selectbox(key="new_user_role").select(role)
    return at.button(key="add_user_submit").click().run()


def test_an_admin_can_add_a_user(users):
    at = add_user(open_page(start("admin"), "Users"), "pat", "pat-pass-2026")
    assert successes(at) == ["User pat added."]
    assert [u for u in at.dataframe[0].value["User"]] == [
        "admin", "olive", "pat"]
    with open_db(users) as storage:
        assert storage.get_user("pat").role == "operator"
        entry = storage.get_activity(action="user_registered")[0]
        assert (entry.actor, entry.details) == ("admin", "pat (operator)")
    assert sign_in(start(), "pat", "pat-pass-2026").session_state[
        "username"] == "pat"


def test_an_admin_can_add_another_admin(users):
    at = add_user(open_page(start("admin"), "Users"), "kim", "kim-pass-2026",
                  role="admin")
    assert successes(at) == ["User kim added."]
    with open_db(users) as storage:
        assert storage.get_user("kim").role == "admin"


def test_adding_a_user_with_a_weak_password_or_a_taken_name_fails(users):
    at = open_page(start("admin"), "Users")
    add_user(at, "pat", "short")
    assert errors(at) == ["Password must be at least 8 characters"]
    add_user(at, "OLIVE", "another-pass-2026")
    assert "already exists" in errors(at)[0]
    with open_db(users) as storage:
        assert [u.username for u in storage.list_users()] == [
            "admin", "olive"]


def test_an_admin_can_unlock_an_account(users):
    with open_db(users) as storage:
        storage.set_locked("olive", True)
    at = open_page(start("admin"), "Users")
    assert list(at.dataframe[0].value["Locked"]) == ["No", "Yes"]
    at.selectbox(key="unlock_name").select("olive")
    at.button(key="unlock_submit").click().run()
    assert successes(at) == ["olive unlocked."]
    with open_db(users) as storage:
        assert storage.get_user("olive").locked is False
        entry = storage.get_activity(action="user_unlocked")[0]
        assert (entry.actor, entry.details) == ("admin", "olive")
    assert sign_in(start(), "olive", OLIVE_PASSWORD).session_state[
        "username"] == "olive"


def test_the_users_page_says_when_no_account_is_locked(users):
    at = open_page(start("admin"), "Users")
    assert any("No account is locked." in c.value for c in at.caption)


def change_role(at, username, role):
    at.selectbox(key="role_name").select(username)
    at.selectbox(key="role_new").select(role)
    return at.button(key="role_submit").click().run()


def test_roles_can_be_changed_but_the_last_admin_is_protected(users):
    at = open_page(start("admin"), "Users")
    change_role(at, "admin", "operator")            # the only admin
    assert errors(at) == [
        "this is the last admin: make someone else an admin first"]
    change_role(at, "olive", "admin")
    assert successes(at) == ["olive is now admin."]
    with open_db(users) as storage:
        assert storage.get_user("olive").role == "admin"
    change_role(at, "olive", "operator")
    assert successes(at) == ["olive is now operator."]
    with open_db(users) as storage:
        assert storage.get_user("olive").role == "operator"
        details = [e.details for e in storage.get_activity(
            action="role_changed")]
        assert details == ["olive: admin -> operator",
                           "olive: operator -> admin"]
