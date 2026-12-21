"""Demo: roles, permissions and a tamper-proof audit trail."""
import sqlite3
from pathlib import Path

from robowatch.access import VIEW_FLEET, AccessControl
from robowatch.alerts import Monitor
from robowatch.auth import ROLE_ADMIN, AuthService
from robowatch.errors import LastAdminError, PermissionDeniedError
from robowatch.models import Fleet
from robowatch.storage import Storage

DB_PATH = "data/access_demo.db"


def try_it(description, action):
    """Run one action and say whether it was allowed."""
    try:
        action()
        print(f"  allowed : {description}")
    except (PermissionDeniedError, LastAdminError) as error:
        print(f"  REFUSED : {description} - {error}")


def main():
    Path(DB_PATH).unlink(missing_ok=True)       # start fresh each run
    storage = Storage(DB_PATH)
    auth = AuthService(storage)
    access = AccessControl(auth)
    monitor = Monitor(Fleet(), storage)

    # The very first admin is created directly: nobody exists yet who
    # could approve it. After that, only admins create users.
    auth.register("admin", "admin-pass-2026", role=ROLE_ADMIN)
    admin = auth.login("admin", "admin-pass-2026")
    access.register_user(admin, "olive", "olive-pass-2026")
    olive = auth.login("olive", "olive-pass-2026")

    print("Olive (operator) tries to:")
    try_it("look at the fleet", lambda: access.require(olive, VIEW_FLEET))
    try_it("add robot R1", lambda: access.add_robot(olive, monitor, "R1"))
    try_it("create a user",
           lambda: access.register_user(olive, "mallory", "mallory-pass-1"))
    try_it("read the audit trail", lambda: access.view_activity(olive))

    print("Admin tries to:")
    try_it("add robot R1", lambda: access.add_robot(admin, monitor, "R1"))
    try_it("promote olive to admin",
           lambda: access.change_role(admin, "olive", ROLE_ADMIN))
    try_it("demote olive back to operator",
           lambda: access.change_role(admin, "olive", "operator"))
    try_it("demote himself, the last admin",
           lambda: access.change_role(admin, "admin", "operator"))

    print("Someone tries to rewrite history in the database:")
    for sql in ("UPDATE activity_log SET actor = 'nobody'",
                "DELETE FROM activity_log"):
        try:
            storage.conn.execute(sql)
        except sqlite3.IntegrityError as error:
            print(f"  blocked : {sql} -> {error}")

    print("\nAudit trail (oldest first):")
    for entry in reversed(access.view_activity(admin)):
        print(f"  {entry.actor:<6} | {entry.action:<17} | {entry.details}")
    storage.close()


if __name__ == "__main__":
    main()
