"""RoboWatch: robot fleet health monitor."""
import logging

from robowatch.models import Fleet, Reading, Robot

# A library must not print log messages on its own. This handler swallows
# them until the program calls setup_logging() (see logging_setup.py).
logging.getLogger("robowatch").addHandler(logging.NullHandler())

__all__ = ["Fleet", "Reading", "Robot"]
