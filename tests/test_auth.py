import logging

import pytest

from robowatch.auth import (MAX_FAILED_LOGINS, ROLE_ADMIN, ROLE_OPERATOR,
                            AuthService)
from robowatch.errors import (AccountLockedError, AuthenticationError,
                              DuplicateUserError, InvalidRoleError,
                              InvalidUsernameError, WeakPasswordError)
from robowatch.storage import Storage

GOOD = "correct-horse-9"


@pytest.fixture
def auth():
    return AuthService(Storage())


@pytest.fixture
def alice(auth):
    return auth.register("alice", GOOD)


def actions(auth, actor=None):
    """Activity actions, oldest first."""
    entries = auth.storage.get_activity(actor=actor)
    return [e.action for e in reversed(entries)]


# --- registering ---------------------------------------------------------

def test_register_creates_a_user_with_the_default_role(auth):
    user = auth.register("alice", GOOD)
    assert user.username == "alice"
    assert user.role == ROLE_OPERATOR
    assert user.locked is False
    assert user.failed_logins == 0


def test_the_password_is_stored_hashed_never_as_typed(auth, alice):
    stored = auth.storage.get_password_hash("alice")
    assert GOOD not in stored
    assert stored.startswith("scrypt$")
    # The raw database file must not contain the password either.
    dump = "\n".join(auth.storage.conn.iterdump())
    assert GOOD not in dump


def test_an_admin_can_be_registered(auth):
    assert auth.register("boss", GOOD, role=ROLE_ADMIN).role == ROLE_ADMIN


def test_unknown_role_is_refused(auth):
    with pytest.raises(InvalidRoleError):
        auth.register("alice", GOOD, role="superhero")
    assert auth.storage.list_users() == []


@pytest.mark.parametrize("name", ["", "ab", "a" * 33, "has space",
                                  "semi;colon", "quote'", "new\nline", None,
                                  42])
def test_bad_usernames_are_refused(auth, name):
    with pytest.raises(InvalidUsernameError):
        auth.register(name, GOOD)
    assert auth.storage.list_users() == []


@pytest.mark.parametrize("password", ["short", "1234567", " " * 10,
                                      "x" * 129, None, 12345678])
def test_weak_passwords_are_refused(auth, password):
    with pytest.raises(WeakPasswordError):
        auth.register("alice", password)
    assert auth.storage.list_users() == []


def test_password_equal_to_the_username_is_refused(auth):
    with pytest.raises(WeakPasswordError):
        auth.register("alice_smith", "Alice_Smith")


def test_duplicate_username_is_refused_ignoring_letter_case(auth, alice):
    with pytest.raises(DuplicateUserError):
        auth.register("ALICE", GOOD)
    assert len(auth.storage.list_users()) == 1


def test_the_database_itself_also_refuses_duplicates(auth, alice):
    with pytest.raises(DuplicateUserError):
        auth.storage.add_user("Alice", "hash", ROLE_OPERATOR)


def test_registration_is_written_to_the_activity_log(auth):
    auth.register("alice", GOOD, actor="boss")
    entry = auth.storage.get_activity(action="user_registered")[0]
    assert (entry.actor, entry.details) == ("boss", "alice (operator)")


# --- logging in ----------------------------------------------------------

def test_right_password_logs_in_and_returns_the_user(auth, alice):
    user = auth.login("alice", GOOD)
    assert user.username == "alice"
    assert actions(auth, "alice") == ["login"]


def test_username_is_not_case_sensitive_but_the_password_is(auth, alice):
    assert auth.login("ALICE", GOOD).username == "alice"
    with pytest.raises(AuthenticationError):
        auth.login("alice", GOOD.upper())


def test_wrong_password_is_refused_and_logged(auth, alice):
    with pytest.raises(AuthenticationError):
        auth.login("alice", "wrong-password")
    assert actions(auth, "alice") == ["login_failed"]


def test_unknown_user_gets_the_same_message_as_a_wrong_password(auth, alice):
    with pytest.raises(AuthenticationError) as unknown:
        auth.login("nobody", GOOD)
    with pytest.raises(AuthenticationError) as wrong:
        auth.login("alice", "wrong-password")
    assert str(unknown.value) == str(wrong.value)
    # ...but the activity log (for administrators) still records the reason.
    details = [e.details for e in auth.storage.get_activity(
        action="login_failed")]
    assert "unknown user" in details and "wrong password" in details


@pytest.mark.parametrize("username,password", [
    (None, GOOD), ("alice", None), (123, 456), ("alice", b"bytes"),
    ("", ""), ("alice'; DROP TABLE users; --", GOOD),
])
def test_odd_login_input_fails_cleanly(auth, alice, username, password):
    with pytest.raises(AuthenticationError):
        auth.login(username, password)
    assert auth.storage.get_user("alice") is not None   # table still there


def test_sql_in_the_username_is_just_text(auth, alice):
    with pytest.raises(AuthenticationError):
        auth.login("x' OR '1'='1", "anything-at-all")


# --- locking -------------------------------------------------------------

def test_wrong_passwords_are_counted(auth, alice):
    for expected in (1, 2, 3):
        with pytest.raises(AuthenticationError):
            auth.login("alice", "wrong-password")
        assert auth.storage.get_user("alice").failed_logins == expected


def test_a_right_password_resets_the_counter(auth, alice):
    for _ in range(MAX_FAILED_LOGINS - 1):
        with pytest.raises(AuthenticationError):
            auth.login("alice", "wrong-password")
    auth.login("alice", GOOD)
    assert auth.storage.get_user("alice").failed_logins == 0
    # ...so it takes a full set of failures again to lock the account.
    with pytest.raises(AuthenticationError) as error:
        auth.login("alice", "wrong-password")
    assert not isinstance(error.value, AccountLockedError)


def test_the_fifth_wrong_password_locks_the_account(auth, alice):
    for _ in range(MAX_FAILED_LOGINS - 1):
        with pytest.raises(AuthenticationError) as error:
            auth.login("alice", "wrong-password")
        assert not isinstance(error.value, AccountLockedError)
    with pytest.raises(AccountLockedError):
        auth.login("alice", "wrong-password")
    assert auth.storage.get_user("alice").locked is True
    assert "account_locked" in actions(auth, "alice")


def test_a_locked_account_refuses_even_the_right_password(auth, alice):
    for _ in range(MAX_FAILED_LOGINS):
        with pytest.raises(AuthenticationError):
            auth.login("alice", "wrong-password")
    with pytest.raises(AccountLockedError):
        auth.login("alice", GOOD)
    assert actions(auth, "alice")[-1] == "login_blocked"


def test_unlocking_lets_the_user_in_again(auth, alice):
    for _ in range(MAX_FAILED_LOGINS):
        with pytest.raises(AuthenticationError):
            auth.login("alice", "wrong-password")
    auth.storage.set_locked("alice", False)
    assert auth.login("alice", GOOD).locked is False
    assert auth.storage.get_user("alice").failed_logins == 0


def test_failures_are_kept_even_though_login_raises(auth, alice):
    # The counter must survive the exception (it is committed first).
    with pytest.raises(AuthenticationError):
        auth.login("alice", "wrong-password")
    assert auth.storage.get_user("alice").failed_logins == 1
    assert len(auth.storage.get_activity(action="login_failed")) == 1


def test_locking_one_user_does_not_affect_another(auth, alice):
    auth.register("bob", GOOD)
    for _ in range(MAX_FAILED_LOGINS):
        with pytest.raises(AuthenticationError):
            auth.login("alice", "wrong-password")
    assert auth.login("bob", GOOD).username == "bob"


# --- logging --------------------------------------------------------------

def test_failed_logins_appear_in_the_technical_log(auth, alice, caplog):
    with caplog.at_level(logging.WARNING, logger="robowatch"):
        with pytest.raises(AuthenticationError):
            auth.login("alice", "wrong-password")
    assert "Failed login" in caplog.text and "alice" in caplog.text


def test_passwords_never_appear_in_any_log(auth, caplog):
    with caplog.at_level(logging.DEBUG, logger="robowatch"):
        auth.register("alice", GOOD)
        auth.login("alice", GOOD)
        with pytest.raises(AuthenticationError):
            auth.login("alice", "wrong-password-xyz")
    assert GOOD not in caplog.text
    assert "wrong-password-xyz" not in caplog.text
    everything = " ".join(e.details for e in auth.storage.get_activity())
    assert GOOD not in everything and "wrong-password-xyz" not in everything
