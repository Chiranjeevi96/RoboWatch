"""Demo: register users, log in, get locked out, read the activity log."""
from pathlib import Path

from robowatch.auth import MAX_FAILED_LOGINS, ROLE_ADMIN, AuthService
from robowatch.errors import AccountLockedError, AuthenticationError
from robowatch.storage import Storage

DB_PATH = "data/auth_demo.db"


def attempt(auth, username, password):
    """Try one login and print what happened (never the password)."""
    try:
        user = auth.login(username, password)
        print(f"  login {username!r}: OK (role: {user.role})")
    except AccountLockedError as error:
        print(f"  login {username!r}: LOCKED - {error}")
    except AuthenticationError as error:
        print(f"  login {username!r}: refused - {error}")


def main():
    Path(DB_PATH).unlink(missing_ok=True)       # start fresh each run
    storage = Storage(DB_PATH)
    auth = AuthService(storage)

    auth.register("admin", "admin-pass-2026", role=ROLE_ADMIN)
    auth.register("alice", "alice-pass-2026", actor="admin")
    print("Users:", ", ".join(f"{u.username} ({u.role})"
                              for u in storage.list_users()))
    scheme, n, r, p, *_ = storage.get_password_hash("alice").split("$")
    print(f"Alice's password is stored only as a {scheme} hash "
          f"(n={n}, r={r}, p={p}) with her own random salt.")

    print("\nLogins:")
    attempt(auth, "alice", "alice-pass-2026")
    for _ in range(MAX_FAILED_LOGINS):
        attempt(auth, "alice", "not-her-password")
    attempt(auth, "alice", "alice-pass-2026")   # locked: even the right one
    attempt(auth, "nobody", "whatever-123")
    attempt(auth, "admin", "admin-pass-2026")

    print("\nActivity log (oldest first):")
    for entry in reversed(storage.get_activity()):
        print(f"  {entry.actor:<7} | {entry.action:<15} | {entry.details}")
    storage.close()


if __name__ == "__main__":
    main()
