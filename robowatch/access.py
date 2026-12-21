"""Roles and permissions (authorization: what you are ALLOWED to do).

Authentication (auth.py) proves who someone is. This module decides what
that person may do, and records every refusal in the activity log.
"""
import logging

from robowatch.auth import ROLE_ADMIN, ROLE_OPERATOR, ROLES
from robowatch.errors import (InvalidRoleError, LastAdminError,
                              PermissionDeniedError, UnknownUserError)

logger = logging.getLogger(__name__)

# Things a user can try to do.
VIEW_FLEET = "view_fleet"
VIEW_ALERTS = "view_alerts"
VIEW_ACTIVITY = "view_activity"     # the audit trail
ADD_ROBOT = "add_robot"
MANAGE_USERS = "manage_users"       # register, unlock, change roles

# Who may do what. Anything not listed here is forbidden.
ROLE_PERMISSIONS = {
    ROLE_OPERATOR: frozenset({VIEW_FLEET, VIEW_ALERTS}),
    ROLE_ADMIN: frozenset({VIEW_FLEET, VIEW_ALERTS, VIEW_ACTIVITY,
                           ADD_ROBOT, MANAGE_USERS}),
}


class AccessControl:
    """Checks permissions and carries out administrator actions."""

    def __init__(self, auth):
        self.auth = auth
        self.storage = auth.storage

    # -- the permission check ----------------------------------------------

    def can(self, user, permission):
        """True if this user may do this. Never raises.

        The user is looked up again in the database every time, so a
        demotion or a lock takes effect immediately, even for someone who
        is still holding an older copy of their User record.
        """
        username = getattr(user, "username", None)
        if not isinstance(username, str):
            return False
        current = self.storage.get_user(username)
        if current is None or current.locked:
            return False
        return permission in ROLE_PERMISSIONS.get(current.role, frozenset())

    def require(self, user, permission):
        """Raise PermissionDeniedError (and log it) unless allowed."""
        if self.can(user, permission):
            return
        name = getattr(user, "username", None)
        actor = name if isinstance(name, str) else "anonymous"
        self.storage.log_activity(actor[:64], "permission_denied", permission)
        logger.warning("Permission denied: %s tried %s", actor, permission)
        raise PermissionDeniedError(
            f"you are not allowed to do this ({permission})")

    # -- actions that need a permission -----------------------------------

    def add_robot(self, acting_user, monitor, label):
        self.require(acting_user, ADD_ROBOT)
        return monitor.add_robot(label, actor=acting_user.username)

    def view_activity(self, acting_user, actor=None, action=None,
                      limit=None):
        self.require(acting_user, VIEW_ACTIVITY)
        return self.storage.get_activity(actor=actor, action=action,
                                         limit=limit)

    def list_users(self, acting_user):
        self.require(acting_user, MANAGE_USERS)
        return self.storage.list_users()

    def register_user(self, acting_user, username, password,
                      role=ROLE_OPERATOR):
        self.require(acting_user, MANAGE_USERS)
        return self.auth.register(username, password, role,
                                  actor=acting_user.username)

    def unlock_user(self, acting_user, username):
        self.require(acting_user, MANAGE_USERS)
        target = self._existing_user(username)
        with self.storage.transaction():
            self.storage.set_locked(target.username, False)
            self.storage.log_activity(acting_user.username, "user_unlocked",
                                      target.username)
        logger.info("User %s unlocked by %s", target.username,
                    acting_user.username)
        return self.storage.get_user(target.username)

    def change_role(self, acting_user, username, new_role):
        self.require(acting_user, MANAGE_USERS)
        if new_role not in ROLES:
            raise InvalidRoleError(
                f"role must be one of {', '.join(ROLES)}, got {new_role!r}")
        target = self._existing_user(username)
        if target.role == new_role:
            return target       # nothing to change, nothing to record
        if (target.role == ROLE_ADMIN
                and self.storage.count_users_with_role(ROLE_ADMIN) <= 1):
            raise LastAdminError(
                "this is the last admin: make someone else an admin first")
        with self.storage.transaction():
            self.storage.set_role(target.username, new_role)
            self.storage.log_activity(
                acting_user.username, "role_changed",
                f"{target.username}: {target.role} -> {new_role}")
        logger.info("Role of %s changed from %s to %s by %s",
                    target.username, target.role, new_role,
                    acting_user.username)
        return self.storage.get_user(target.username)

    def _existing_user(self, username):
        user = self.storage.get_user(username) if isinstance(
            username, str) else None
        if user is None:
            raise UnknownUserError(f"no user named {username!r}")
        return user
