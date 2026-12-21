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
