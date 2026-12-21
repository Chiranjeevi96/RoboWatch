"""The RoboWatch dashboard. Start it with:  streamlit run app.py

Streamlit re-runs this whole file from the top every time someone clicks
something. What must survive between runs is kept in st.session_state.
"""
from pathlib import Path

import pandas as pd
import streamlit as st

from robowatch.access import (MANAGE_USERS, VIEW_ACTIVITY, VIEW_ALERTS,
                              VIEW_FLEET, AccessControl)
from robowatch.alerts import CRITICAL, WARNING
from robowatch.auth import ROLE_ADMIN, ROLES, AuthService
from robowatch.dashboard import (STATUSES, activity_rows, alert_rows,
                                 db_path, fleet_status, reading_series,
                                 severity_name, status_counts, user_rows)
from robowatch.errors import (AuthenticationError, PermissionDeniedError,
                              RoboWatchError)
from robowatch.logging_setup import setup_logging
from robowatch.storage import Storage


@st.cache_resource
def start_logging(log_file):
    """Switch the technical log on once per program run, not on every click."""
    setup_logging(log_file)
    return log_file


def flash(message):
    """Show a message on the next run (a click causes a re-run)."""
    st.session_state["flash"] = message


def show_flash():
    message = st.session_state.pop("flash", None)
    if message:
        st.success(message)


def run_action(action, success_message):
    """Do an administrator action; show the problem or the success."""
    try:
        action()
    except RoboWatchError as error:
        st.error(str(error))
    else:
        flash(success_message)
        st.rerun()


# --- before login ------------------------------------------------------------

def first_run_page(auth):
    st.title("RoboWatch - first-time setup")
    st.info("There are no users yet. Create the administrator account. "
            "This page disappears once it exists.")
    with st.form("first_admin"):
        username = st.text_input("Administrator username", key="setup_user")
        password = st.text_input("Password", type="password", key="setup_pw")
        again = st.text_input("Repeat the password", type="password",
                              key="setup_pw2")
        submitted = st.form_submit_button("Create administrator",
                                          key="setup_submit")
    if not submitted:
        return
    if password != again:
        st.error("The two passwords are different.")
        return
    run_action(lambda: auth.register(username, password, role=ROLE_ADMIN),
               "Administrator created. Please sign in.")


def login_page(auth):
    st.title("RoboWatch")
    st.caption("Robot fleet health monitor")
    show_flash()
    with st.form("login"):
        username = st.text_input("Username", key="login_user")
        password = st.text_input("Password", type="password", key="login_pw")
        submitted = st.form_submit_button("Sign in", key="login_submit")
    if not submitted:
        return
    try:
        user = auth.login(username, password)
    except AuthenticationError as error:    # also covers a locked account
        st.error(str(error))
    else:
        st.session_state["username"] = user.username
        st.rerun()


def current_user(storage):
    """The signed-in user, looked up again in the database on every run, so
    a locked or removed account is signed out at once."""
    name = st.session_state.get("username")
    user = storage.get_user(name) if name else None
    if user is None or user.locked:
        st.session_state.pop("username", None)
        return None
    return user


# --- the pages ---------------------------------------------------------------

def fleet_page(storage, access, user):
    st.header("Fleet status")
    rows = fleet_status(storage)
    if not rows:
        st.info("No robots yet. Run  python seed_demo.py  to create demo data.")
        return
    counts = status_counts(rows)
    for column, name in zip(st.columns(len(STATUSES)), STATUSES):
        column.metric(name, counts[name])
    st.dataframe(rows, hide_index=True, width="stretch")

    st.subheader("Trend")
    label = st.selectbox("Robot", [row["Robot"] for row in rows],
                         key="trend_robot")
    series = reading_series(storage, label)
    if series:
        frame = pd.DataFrame(series).set_index("Time")
        st.caption("Temperature (C)")
        st.line_chart(frame[["Temperature (C)"]], width="stretch")
        st.caption("Battery (%)")
        st.line_chart(frame[["Battery (%)"]], width="stretch")


def alerts_page(storage, access, user):
    st.header("Alerts")
    left, right = st.columns(2)
    robot = left.selectbox("Robot", ["All robots"] + storage.robot_labels(),
                           key="alert_robot")
    severity = right.selectbox("Severity", ["All", severity_name(CRITICAL),
                                            severity_name(WARNING)],
                               key="alert_severity")
    rows = alert_rows(storage,
                      robot=None if robot == "All robots" else robot,
                      severity=None if severity == "All" else severity)
    if not rows:
        st.info("No alerts match.")
        return
    st.caption(f"{len(rows)} alerts, newest first (at most 200 are shown).")
    st.dataframe(rows, hide_index=True, width="stretch")


def activity_page(storage, access, user):
    st.header("Activity log")
    st.caption("Everything that happened, newest first. Entries cannot be "
               "changed or deleted, not even by an administrator.")
    first, second, third = st.columns(3)
    actor = first.text_input("Who (exact name)", key="act_actor").strip()
    action = second.text_input("Action (for example login_failed)",
                               key="act_action").strip()
    limit = third.selectbox("Show at most", [50, 200, 1000], index=1,
                            key="act_limit")
    entries = access.view_activity(user, actor=actor or None,
                                   action=action or None, limit=limit)
    if not entries:
        st.info("No entries match.")
        return
    st.dataframe(activity_rows(entries), hide_index=True, width="stretch")


def users_page(storage, access, user):
    st.header("Users")
    users = access.list_users(user)
    st.dataframe(user_rows(users), hide_index=True, width="stretch")

    st.subheader("Add a user")
    with st.form("add_user", clear_on_submit=True):
        new_name = st.text_input("Username", key="new_user_name")
        new_password = st.text_input("Password", type="password",
                                     key="new_user_pw")
        new_role = st.selectbox("Role", ROLES, key="new_user_role")
        added = st.form_submit_button("Add user", key="add_user_submit")
    if added:
        run_action(lambda: access.register_user(user, new_name, new_password,
                                                new_role),
                   f"User {new_name} added.")

    st.subheader("Unlock an account")
    locked = [u.username for u in users if u.locked]
    if not locked:
        st.caption("No account is locked.")
    else:
        with st.form("unlock_user"):
            who = st.selectbox("Locked account", locked, key="unlock_name")
            unlock = st.form_submit_button("Unlock", key="unlock_submit")
        if unlock:
            run_action(lambda: access.unlock_user(user, who),
                       f"{who} unlocked.")

    st.subheader("Change a role")
    with st.form("change_role"):
        target = st.selectbox("User", [u.username for u in users],
                              key="role_name")
        role = st.selectbox("New role", ROLES, key="role_new")
        change = st.form_submit_button("Change role", key="role_submit")
    if change:
        run_action(lambda: access.change_role(user, target, role),
                   f"{target} is now {role}.")


# Page title, the permission that opens it, the function that draws it.
PAGES = [
    ("Fleet", VIEW_FLEET, fleet_page),
    ("Alerts", VIEW_ALERTS, alerts_page),
    ("Activity log", VIEW_ACTIVITY, activity_page),
    ("Users", MANAGE_USERS, users_page),
]


def dashboard(storage, access, user):
    allowed = [page for page in PAGES if access.can(user, page[1])]
    with st.sidebar:
        st.subheader("RoboWatch")
        st.write(f"Signed in as **{user.username}** ({user.role})")
        if st.button("Sign out", key="logout"):
            st.session_state.pop("username", None)
            st.rerun()
        if allowed:
            choice = st.radio("Page", [title for title, _, _ in allowed])
        st.caption(f"{storage.count_readings()} readings and "
                   f"{storage.count_alerts()} alerts stored")
    if not allowed:
        st.warning("Your account is not allowed to see anything.")
        return
    _, permission, draw = next(page for page in allowed if page[0] == choice)
    show_flash()
    try:
        access.require(user, permission)    # checked again, and logged if refused
        draw(storage, access, user)
    except PermissionDeniedError as error:
        st.error(str(error))


def main():
    st.set_page_config(page_title="RoboWatch", layout="wide")
    path = db_path()
    start_logging(str(Path(path).with_suffix(".log")))
    storage = Storage(path)     # opened for this run only, closed below
    try:
        auth = AuthService(storage)
        if not storage.list_users():
            first_run_page(auth)
            return
        user = current_user(storage)
        if user is None:
            login_page(auth)
            return
        dashboard(storage, AccessControl(auth), user)
    finally:
        storage.close()


main()
