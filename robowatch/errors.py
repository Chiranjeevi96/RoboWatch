"""Errors that RoboWatch raises on purpose, so callers can handle them."""


class RoboWatchError(Exception):
    """Base class for every RoboWatch error."""


class UnknownRobotError(RoboWatchError):
    """No robot with that label exists."""


class DuplicateRobotError(RoboWatchError):
    """A robot with that label already exists."""


class NoReadingsError(RoboWatchError):
    """The robot has not reported any reading yet."""


class InvalidReadingError(RoboWatchError):
    """A reading is not a sensible number (wrong type or out of range)."""


class InvalidUsernameError(RoboWatchError):
    """A username has the wrong length or contains forbidden characters."""


class WeakPasswordError(RoboWatchError):
    """A password does not meet the minimum rules."""


class DuplicateUserError(RoboWatchError):
    """A user with that name already exists."""


class AuthenticationError(RoboWatchError):
    """Login failed. The message never says whether the name or password
    was wrong, so an attacker cannot use it to find real usernames."""


class AccountLockedError(AuthenticationError):
    """Too many wrong passwords: the account is locked."""


class InvalidRoleError(RoboWatchError):
    """A role name is not one of the roles RoboWatch knows."""


class PermissionDeniedError(RoboWatchError):
    """The logged-in user's role does not allow this action."""


class UnknownUserError(RoboWatchError):
    """No user with that name exists."""


class LastAdminError(RoboWatchError):
    """The last remaining admin cannot be demoted (nobody could manage
    users afterwards)."""


class TrainingDataError(RoboWatchError):
    """There is not enough (or not usable) history to train the model."""
