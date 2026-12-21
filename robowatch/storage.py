"""Save RoboWatch data to a SQLite database and load it back."""
import logging
import sqlite3
from collections import namedtuple
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from robowatch.alerts import Alert
from robowatch.errors import DuplicateUserError
from robowatch.models import Fleet, Reading

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS robots (
    label TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS readings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    robot_label   TEXT    NOT NULL REFERENCES robots(label),
    temperature   REAL    NOT NULL,
    battery_level INTEGER NOT NULL,
    timestamp     TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_readings_robot
    ON readings (robot_label, id);
CREATE TABLE IF NOT EXISTS alerts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    robot_label TEXT    NOT NULL REFERENCES robots(label),
    kind        TEXT    NOT NULL,
    severity    INTEGER NOT NULL,
    message     TEXT    NOT NULL,
    timestamp   TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS activity_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    actor     TEXT NOT NULL,
    action    TEXT NOT NULL,
    details   TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER IF NOT EXISTS activity_log_no_update
BEFORE UPDATE ON activity_log
BEGIN
    SELECT RAISE(ABORT, 'the activity log is append-only');
END;
CREATE TRIGGER IF NOT EXISTS activity_log_no_delete
BEFORE DELETE ON activity_log
BEGIN
    SELECT RAISE(ABORT, 'the activity log is append-only');
END;
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL DEFAULT 'operator',
    failed_logins INTEGER NOT NULL DEFAULT 0,
    locked        INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT    NOT NULL
);
"""

ActivityEntry = namedtuple("ActivityEntry",
                           "id timestamp actor action details")
# A user as the rest of the program sees it. The password hash is not in
# here on purpose: it can only be fetched by get_password_hash().
User = namedtuple("User",
                  "id username role failed_logins locked created_at")


def _utc_now_text():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class Storage:
    """A SQLite database holding robots, readings, alerts and activity.

    Every value goes into the SQL through a `?` placeholder, never by
    pasting text into the query. That is what stops SQL injection.
    """

    def __init__(self, path=":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self._depth = 0
        logger.info("Opened database %s", path)

    def close(self):
        self.conn.close()

    @contextmanager
    def transaction(self):
        """Group several saves into one all-or-nothing commit.

        Nothing is final until the block ends. If an error happens inside,
        every save in the block is undone. Blocks can be nested: an inner
        block simply joins the outer one.
        """
        if self._depth > 0:
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
            return
        self._depth = 1
        try:
            with self.conn:
                yield
        except Exception:
            logger.exception("Transaction rolled back")
            raise
        finally:
            self._depth = 0

    def _write(self, sql, params=()):
        if self._depth > 0:
            self.conn.execute(sql, params)
        else:
            with self.conn:     # commits on success, undoes on error
                self.conn.execute(sql, params)

    def _ensure_robot(self, label):
        self._write("INSERT OR IGNORE INTO robots (label) VALUES (?)",
                    (label,))

    def add_robot(self, label):
        self._ensure_robot(label)

    def save_reading(self, label, reading):
        self._ensure_robot(label)
        self._write(
            "INSERT INTO readings "
            "(robot_label, temperature, battery_level, timestamp) "
            "VALUES (?, ?, ?, ?)",
            (label, reading.temperature, reading.battery_level,
             reading.timestamp))

    def save_alert(self, alert):
        self._ensure_robot(alert.robot_label)
        self._write(
            "INSERT INTO alerts "
            "(robot_label, kind, severity, message, timestamp) "
            "VALUES (?, ?, ?, ?, ?)",
            (alert.robot_label, alert.kind, alert.severity, alert.message,
             alert.timestamp))

    def log_activity(self, actor, action, details="", timestamp=None):
        """Record who did what, and when (UTC).

        Entries are only ever added: the database itself refuses to change
        or delete them (see the triggers in SCHEMA).
        """
        if timestamp is None:
            timestamp = _utc_now_text()
        self._write(
            "INSERT INTO activity_log (timestamp, actor, action, details) "
            "VALUES (?, ?, ?, ?)",
            (timestamp, actor, action, details))

    def get_activity(self, actor=None, action=None, limit=None):
        """Activity entries, newest first. Optionally filtered."""
        sql = ("SELECT id, timestamp, actor, action, details "
               "FROM activity_log")
        conditions = []
        params = []
        if actor is not None:
            conditions.append("actor = ?")
            params.append(actor)
        if action is not None:
            conditions.append("action = ?")
            params.append(action)
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        rows = self.conn.execute(sql, params).fetchall()
        return [ActivityEntry(*row) for row in rows]

    def add_user(self, username, password_hash, role, created_at=None):
        """Save a new user. Raises DuplicateUserError if the name is taken
        (names are compared ignoring upper/lower case)."""
        try:
            self._write(
                "INSERT INTO users (username, password_hash, role, "
                "created_at) VALUES (?, ?, ?, ?)",
                (username, password_hash, role,
                 created_at or _utc_now_text()))
        except sqlite3.IntegrityError:
            raise DuplicateUserError(
                f"user {username!r} already exists") from None

    def get_user(self, username):
        """The user with this name (any letter case), or None."""
        row = self.conn.execute(
            "SELECT id, username, role, failed_logins, locked, created_at "
            "FROM users WHERE username = ?", (username,)).fetchone()
        return self._user_from_row(row)

    def get_password_hash(self, username):
        row = self.conn.execute(
            "SELECT password_hash FROM users WHERE username = ?",
            (username,)).fetchone()
        return row[0] if row else None

    def list_users(self):
        rows = self.conn.execute(
            "SELECT id, username, role, failed_logins, locked, created_at "
            "FROM users ORDER BY username").fetchall()
        return [self._user_from_row(row) for row in rows]

    def record_failed_login(self, username):
        """Count one more wrong password. Returns the new total."""
        self._write("UPDATE users SET failed_logins = failed_logins + 1 "
                    "WHERE username = ?", (username,))
        return self.get_user(username).failed_logins

    def reset_failed_logins(self, username):
        self._write("UPDATE users SET failed_logins = 0 "
                    "WHERE username = ?", (username,))

    def set_locked(self, username, locked):
        """Lock or unlock an account. Unlocking also clears the counter."""
        self._write("UPDATE users SET locked = ?, "
                    "failed_logins = CASE WHEN ? THEN failed_logins "
                    "ELSE 0 END WHERE username = ?",
                    (int(locked), int(locked), username))

    def set_role(self, username, role):
        self._write("UPDATE users SET role = ? WHERE username = ?",
                    (role, username))

    def count_users_with_role(self, role):
        return self.conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = ?",
            (role,)).fetchone()[0]

    @staticmethod
    def _user_from_row(row):
        if row is None:
            return None
        return User(row[0], row[1], row[2], row[3], bool(row[4]), row[5])

    def robot_labels(self):
        rows = self.conn.execute(
            "SELECT label FROM robots ORDER BY label").fetchall()
        return [row[0] for row in rows]

    def get_readings(self, label, limit=None):
        """Readings of one robot, oldest first.

        With `limit`, only the most recent `limit` readings (still returned
        oldest first).
        """
        columns = "SELECT temperature, battery_level, timestamp FROM readings"
        if limit is None:
            rows = self.conn.execute(
                columns + " WHERE robot_label = ? ORDER BY id",
                (label,)).fetchall()
        else:
            rows = self.conn.execute(
                columns + " WHERE robot_label = ? ORDER BY id DESC LIMIT ?",
                (label, limit)).fetchall()
            rows.reverse()
        return [Reading(*row) for row in rows]

    def get_alerts(self, label=None, limit=None):
        """Saved alerts, newest first. Optionally one robot and/or a count."""
        sql = ("SELECT robot_label, kind, severity, message, timestamp "
               "FROM alerts")
        params = []
        if label is not None:
            sql += " WHERE robot_label = ?"
            params.append(label)
        sql += " ORDER BY id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        rows = self.conn.execute(sql, params).fetchall()
        return [Alert(*row) for row in rows]

    def count_readings(self):
        return self.conn.execute("SELECT COUNT(*) FROM readings").fetchone()[0]

    def count_alerts(self):
        return self.conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]

    def load_fleet(self):
        """Rebuild a Fleet, with every robot's readings, from the database."""
        fleet = Fleet()
        for label in self.robot_labels():
            fleet.add_robot(label)
            fleet.robots[label].readings = self.get_readings(label)
        return fleet
