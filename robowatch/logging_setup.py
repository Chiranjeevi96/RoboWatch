"""Switch on RoboWatch's technical log (warnings, errors, debug details).

The technical log is for developers: what went wrong inside the program.
It is different from the activity log in the database, which is for
people: who did what, and when.
"""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def setup_logging(log_file="data/robowatch.log", level=logging.INFO,
                  console=False):
    """Write RoboWatch's technical log to a file (and optionally the screen).

    Call this once, when the program starts. The file rolls over at 1 MB and
    keeps 3 old copies, so it can never fill the disk.
    """
    shutdown_logging()          # no duplicate lines if called twice
    logger = logging.getLogger("robowatch")
    logger.setLevel(level)
    formatter = logging.Formatter(LOG_FORMAT)

    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    handlers = [RotatingFileHandler(log_file, maxBytes=1_000_000,
                                    backupCount=3, encoding="utf-8")]
    if console:
        handlers.append(logging.StreamHandler())
    for handler in handlers:
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger


def shutdown_logging():
    """Close and remove the handlers that setup_logging added."""
    logger = logging.getLogger("robowatch")
    for handler in list(logger.handlers):
        if not isinstance(handler, logging.NullHandler):
            handler.close()
            logger.removeHandler(handler)
