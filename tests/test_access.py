import logging
import sqlite3

import pytest

from robowatch.access import (ADD_ROBOT, MANAGE_USERS, VIEW_ACTIVITY,
                              VIEW_ALERTS, VIEW_FLEET, AccessControl)
from robowatch.alerts import Monitor
from robowatch.auth import (MAX_FAILED_LOGINS, ROLE_ADMIN, ROLE_OPERATOR,
                            AuthService)
from robowatch.errors import (AuthenticationError, InvalidRoleError,
                              LastAdminError, PermissionDeniedError,
                              UnknownUserError)
from robowatch.models import Fleet
from robowatch.storage import Storage

PASSWORD = "correct-horse-9"


@pytest.fixture
def auth():
    return AuthService(Storage())


@pytest.fixture
def access(auth):
    return AccessControl(auth)


@pytest.fixture
def boss(auth):
    return auth.register("boss", PASSWORD, role=ROLE_ADMIN)


@pytest.fixture
def olive(auth):
    return auth.register("olive", PASSWORD, role=ROLE_OPERATOR)


def denied_entries(auth):
    return auth.storage.get_activity(action="permission_denied")


# --- the permission table -------------------------------------------------

@pytest.mark.parametrize("permission", [VIEW_FLEET, VIEW_ALERTS])
def test_operators_may_look(access, olive, permission):
    assert access.can(olive, permission) is True


@pytest.mark.parametrize("permission", [VIEW_ACTIVITY, ADD_ROBOT,
                                        MANAGE_USERS, "anything_else"])
def test_operators_may_not_administer(access, olive, permission):
    assert access.can(olive, permission) is False


@pytest.mark.parametrize("permission", [VIEW_FLEET, VIEW_ALERTS,
                                        VIEW_ACTIVITY, ADD_ROBOT,
                                        MANAGE_USERS])
def test_admins_may_do_everything_listed(access, boss, permission):
    assert access.can(boss, permission) is True


def test_unknown_permissions_are_forbidden_even_for_admins(access, boss):
    assert access.can(boss, "launch_rockets") is False


@pytest.mark.parametrize("not_a_user", [None, "boss", 42, object()])
def test_people_who_are_not_logged_in_may_do_nothing(access, not_a_user):
    assert access.can(not_a_user, VIEW_FLEET) is False
    with pytest.raises(PermissionDeniedError):
        access.require(not_a_user, VIEW_FLEET)


def test_require_lets_allowed_users_through_silently(access, auth, olive):
    access.require(olive, VIEW_FLEET)
    assert denied_entries(auth) == []


def test_a_refusal_is_recorded_for_the_audit_trail(access, auth, olive,
                                                   caplog):
    with caplog.at_level(logging.WARNING, logger="robowatch"):
        with pytest.raises(PermissionDeniedError):
            access.require(olive, MANAGE_USERS)
    entry = denied_entries(auth)[0]
    assert (entry.actor, entry.details) == ("olive", MANAGE_USERS)
    assert "Permission denied" in caplog.text and "olive" in caplog.text


# --- rights follow the database, not an old copy of the user ---------------

def test_a_locked_user_loses_all_rights(access, auth, boss):
    assert access.can(boss, MANAGE_USERS)
    auth.storage.set_locked("boss", True)
    assert access.can(boss, MANAGE_USERS) is False
    assert access.can(boss, VIEW_FLEET) is False


def test_a_demoted_admin_loses_rights_at_once(access, boss):
    second = access.auth.register("second", PASSWORD, role=ROLE_ADMIN)
    access.change_role(second, "boss", ROLE_OPERATOR)
    # `boss` is still the old record that says "admin", but it no longer
    # counts: the database is checked every time.
    assert boss.role == ROLE_ADMIN
    assert access.can(boss, MANAGE_USERS) is False
    assert access.can(boss, VIEW_FLEET) is True


# --- administrator actions -------------------------------------------------

def test_admin_can_register_users_and_it_is_recorded(access, auth, boss):
    user = access.register_user(boss, "carol", PASSWORD)
    assert user.role == ROLE_OPERATOR
    entry = auth.storage.get_activity(action="user_registered")[0]
    assert (entry.actor, entry.details) == ("boss", "carol (operator)")


def test_operator_cannot_register_users(access, auth, olive):
    with pytest.raises(PermissionDeniedError):
        access.register_user(olive, "carol", PASSWORD)
    assert auth.storage.get_user("carol") is None
    assert len(denied_entries(auth)) == 1


def test_admin_can_unlock_a_locked_user(access, auth, boss, olive):
    for _ in range(MAX_FAILED_LOGINS):
        with pytest.raises(AuthenticationError):
            auth.login("olive", "wrong-password")
    assert auth.storage.get_user("olive").locked is True
    access.unlock_user(boss, "olive")
    assert auth.login("olive", PASSWORD).username == "olive"
    entry = auth.storage.get_activity(action="user_unlocked")[0]
    assert (entry.actor, entry.details) == ("boss", "olive")


def test_operator_cannot_unlock_anyone(access, auth, olive):
    auth.register("pete", PASSWORD)
    auth.storage.set_locked("pete", True)
    with pytest.raises(PermissionDeniedError):
        access.unlock_user(olive, "pete")
    assert auth.storage.get_user("pete").locked is True


def test_unlocking_a_user_who_does_not_exist(access, boss):
    with pytest.raises(UnknownUserError):
        access.unlock_user(boss, "ghost")


def test_admin_can_change_a_role_and_it_is_recorded(access, auth, boss,
                                                    olive):
    updated = access.change_role(boss, "olive", ROLE_ADMIN)
    assert updated.role == ROLE_ADMIN
    entry = auth.storage.get_activity(action="role_changed")[0]
    assert (entry.actor, entry.details) == ("boss",
                                            "olive: operator -> admin")


def test_changing_to_the_same_role_changes_and_logs_nothing(access, auth,
                                                            boss, olive):
    access.change_role(boss, "olive", ROLE_OPERATOR)
    assert auth.storage.get_activity(action="role_changed") == []


def test_operator_cannot_promote_themselves(access, auth, olive):
    with pytest.raises(PermissionDeniedError):
        access.change_role(olive, "olive", ROLE_ADMIN)
    assert auth.storage.get_user("olive").role == ROLE_OPERATOR


def test_unknown_roles_and_users_are_refused(access, boss, olive):
    with pytest.raises(InvalidRoleError):
        access.change_role(boss, "olive", "superhero")
    with pytest.raises(UnknownUserError):
        access.change_role(boss, "ghost", ROLE_ADMIN)
    with pytest.raises(UnknownUserError):
        access.change_role(boss, None, ROLE_ADMIN)


def test_the_last_admin_cannot_be_demoted(access, auth, boss):
    with pytest.raises(LastAdminError):
        access.change_role(boss, "boss", ROLE_OPERATOR)
    assert auth.storage.get_user("boss").role == ROLE_ADMIN


def test_an_admin_can_be_demoted_when_another_admin_exists(access, auth,
                                                           boss):
    auth.register("second", PASSWORD, role=ROLE_ADMIN)
    access.change_role(boss, "second", ROLE_OPERATOR)
    assert auth.storage.get_user("second").role == ROLE_OPERATOR
    with pytest.raises(LastAdminError):     # boss is the last one now
        access.change_role(boss, "boss", ROLE_OPERATOR)


def test_only_admins_can_list_users(access, boss, olive):
    assert [u.username for u in access.list_users(boss)] == ["boss", "olive"]
    with pytest.raises(PermissionDeniedError):
        access.list_users(olive)


def test_only_admins_can_read_the_audit_trail(access, boss, olive):
    entries = access.view_activity(boss, action="user_registered")
    assert len(entries) == 2
    with pytest.raises(PermissionDeniedError):
        access.view_activity(olive)


def test_adding_a_robot_needs_admin_rights_and_records_who(access, auth,
                                                           boss, olive):
    monitor = Monitor(Fleet(), auth.storage)
    access.add_robot(boss, monitor, "R1")
    assert "R1" in monitor.fleet.robots
    entry = auth.storage.get_activity(action="robot_added")[0]
    assert (entry.actor, entry.details) == ("boss", "R1")
    with pytest.raises(PermissionDeniedError):
        access.add_robot(olive, monitor, "R2")
    assert "R2" not in monitor.fleet.robots


# --- the audit trail cannot be tampered with --------------------------------

def test_activity_entries_cannot_be_edited(auth, boss):
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        auth.storage.conn.execute(
            "UPDATE activity_log SET actor = 'somebody else'")
    assert all(e.actor != "somebody else"
               for e in auth.storage.get_activity())


def test_activity_entries_cannot_be_deleted(auth, boss):
    before = len(auth.storage.get_activity())
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        auth.storage.conn.execute("DELETE FROM activity_log")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        auth.storage.conn.execute(
            "DELETE FROM activity_log WHERE action = 'user_registered'")
    assert len(auth.storage.get_activity()) == before


def test_new_entries_can_still_be_added(auth):
    auth.storage.log_activity("someone", "something", "still works")
    assert auth.storage.get_activity()[0].details == "still works"


def test_a_failed_transaction_still_undoes_its_entries(auth):
    # Rolling back our own uncommitted entries is not tampering.
    with pytest.raises(ValueError):
        with auth.storage.transaction():
            auth.storage.log_activity("x", "y", "z")
            raise ValueError("boom")
    assert auth.storage.get_activity() == []


def test_the_protection_is_stored_in_the_database_file(tmp_path):
    path = str(tmp_path / "audit.db")
    first = Storage(path)
    first.log_activity("a", "b", "c")
    first.close()
    reopened = Storage(path)
    with pytest.raises(sqlite3.IntegrityError):
        reopened.conn.execute("DELETE FROM activity_log")
    reopened.close()
