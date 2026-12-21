"""Users and login (authentication: proving who you are).

Deciding what a logged-in user is ALLOWED to do (authorization) is a
separate job, added with roles in the next step.
"""
import functools
import logging
import re

from robowatch.alerts import SYSTEM
from robowatch.errors import (AccountLockedError, AuthenticationError,
                              DuplicateUserError, InvalidRoleError,
                              InvalidUsernameError, WeakPasswordError)
from robowatch.passwords import (MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH,
                                 hash_password, verify_password)

logger = logging.getLogger(__name__)

ROLE_OPERATOR = "operator"
ROLE_ADMIN = "admin"
ROLES = (ROLE_OPERATOR, ROLE_ADMIN)

MAX_FAILED_LOGINS = 5       # the 5th wrong password in a row locks the account
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9_.-]{3,32}")

# The same words for "no such user" and "wrong password", so the message
# never tells an attacker which usernames exist.
LOGIN_FAILED_MESSAGE = "Wrong username or password."


def validate_username(username):
    """Return the username if it is acceptable, else raise."""
    if not isinstance(username, str) or not USERNAME_PATTERN.fullmatch(
            username):
        raise InvalidUsernameError(
            "Username must be 3 to 32 characters: letters, digits, "
            "'_', '.' or '-'")
    return username


def validate_password(password, username=""):
    """Raise WeakPasswordError unless the password meets the minimum rules."""
    if not isinstance(password, str):
        raise WeakPasswordError("Password must be text")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise WeakPasswordError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise WeakPasswordError(
            f"Password must be at most {MAX_PASSWORD_LENGTH} characters")
    if not password.strip():
        raise WeakPasswordError("Password cannot be only spaces")
    if username and password.lower() == username.lower():
        raise WeakPasswordError("Password must not be the same as the "
                                "username")


@functools.lru_cache(maxsize=1)
def _dummy_hash():
    """A real hash of a made-up password, used to keep timing equal."""
    return hash_password("this-is-not-anyones-password")


class AuthService:
    """Registers users and checks logins, recording everything in the
    activity log."""

    def __init__(self, storage):
        self.storage = storage

    def register(self, username, password, role=ROLE_OPERATOR, actor=SYSTEM):
        """Create a user. Raises a RoboWatchError subclass if anything is
        wrong (bad name, weak password, unknown role, name taken)."""
        validate_username(username)
        validate_password(password, username)
        if role not in ROLES:
            raise InvalidRoleError(
                f"role must be one of {', '.join(ROLES)}, got {role!r}")
        if self.storage.get_user(username) is not None:
            raise DuplicateUserError(f"user {username!r} already exists")
        password_hash = hash_password(password)     # slow, so done first
        with self.storage.transaction():
            self.storage.add_user(username, password_hash, role)
            self.storage.log_activity(actor, "user_registered",
                                      f"{username} ({role})")
        logger.info("User %s registered with role %s by %s",
                    username, role, actor)
        return self.storage.get_user(username)

    def login(self, username, password):
        """Return the User if the password is right, else raise
        AuthenticationError (or AccountLockedError)."""
        if not isinstance(username, str) or not isinstance(password, str):
            raise AuthenticationError(LOGIN_FAILED_MESSAGE)
        user = self.storage.get_user(username)

        if user is None:
            # Do the same slow work as for a real user, so the response
            # time does not reveal that the name does not exist.
            verify_password(password, _dummy_hash())
            self._record_failure(username, "unknown user")
            raise AuthenticationError(LOGIN_FAILED_MESSAGE)

        if user.locked:
            self._log(user.username, "login_blocked", "account is locked")
            raise AccountLockedError(
                "This account is locked. Ask an administrator to unlock it.")

        stored_hash = self.storage.get_password_hash(user.username)
        if not verify_password(password, stored_hash):
            now_locked = self._record_failure(user.username, "wrong password",
                                              user=user)
            if now_locked:
                raise AccountLockedError(
                    "Too many wrong passwords: this account is now locked.")
            raise AuthenticationError(LOGIN_FAILED_MESSAGE)

        with self.storage.transaction():
            self.storage.reset_failed_logins(user.username)
            self.storage.log_activity(user.username, "login", "")
        logger.info("User %s logged in", user.username)
        return self.storage.get_user(user.username)

    # -- helpers ----------------------------------------------------------

    def _log(self, actor, action, details):
        # The name was typed by whoever is at the keyboard, so keep it short.
        self.storage.log_activity(actor[:64], action, details)

    def _record_failure(self, username, reason, user=None):
        """Log a failed login; lock the account when the limit is reached.

        Returns True if this failure locked the account. Everything here
        is committed before the caller raises, so a failed login is never
        rolled back.
        """
        locked_now = False
        with self.storage.transaction():
            if user is not None:
                failures = self.storage.record_failed_login(user.username)
                if failures >= MAX_FAILED_LOGINS:
                    self.storage.set_locked(user.username, True)
                    locked_now = True
            self._log(username, "login_failed", reason)
            if locked_now:
                self._log(username, "account_locked",
                          f"{MAX_FAILED_LOGINS} wrong passwords in a row")
        logger.warning("Failed login for %r (%s)", username, reason)
        if locked_now:
            logger.warning("Account %s locked", username)
        return locked_now
