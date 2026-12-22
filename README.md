# RoboWatch

A health monitor for a fleet of robots. It watches temperature and battery
readings, raises alerts with fixed rules **and** a machine-learning model,
stores everything in SQLite, and shows the result in a web dashboard that
you have to sign in to.

![The RoboWatch fleet status page](docs/fleet-status.png)

The robot data is simulated, so the whole project runs on a laptop with no
hardware. The interesting parts are the monitoring logic, the security
design and the way the machine-learning model was chosen: by measuring.

This is a proof of concept. The limits, thresholds and model settings are
example values chosen on simulated data, an idea of how such a system could
work. The exact parameters would be checked and tuned on real robot data
during an actual deployment.

## What it does

- **Rule-based alerts.** Fixed limits (temperature at or above 70 C is a
  warning and at or above 80 C is critical; battery at or below 20% is a
  warning and at or below 10% is critical), plus an "unusual for this robot"
  check: a reading more than 3.5 standard deviations from that robot's own
  recent average.
- **Machine-learning alerts.** An unsupervised model (scikit-learn
  `EllipticEnvelope`) learns what a healthy *combination* of temperature and
  battery drop looks like, and flags combinations the rules cannot see, such
  as a battery that suddenly drains while its level still looks fine. The
  model only speaks when no rule fired, and a broken model never stops the
  monitoring.
- **Most urgent first.** Alerts are kept in a priority queue (a heap), so
  critical problems come before warnings.
- **Storage.** Readings, alerts, users and an activity log live in SQLite
  and survive a restart.
- **Users and security.** Passwords are stored as salted scrypt hashes. An
  account locks after 5 wrong passwords in a row. Wrong password and unknown
  user give the same message. Two roles: an *operator* can view the fleet and
  the alerts; an *admin* can also add robots, manage users and read the
  activity log. Rights are re-read from the database on every action, so
  changing a role or locking an account takes effect at once.
- **Tamper-proof activity log.** Logins, failed logins, lockouts, permission
  denials, user changes, added robots and raised alerts are recorded. The
  database itself refuses to update or delete log entries (SQLite triggers).
- **Web dashboard** (Streamlit): fleet status with trend charts, alert list
  with filters, activity log (admin only), user management (admin only).

## Quick start

You need Python 3.12 or newer (tested on 3.13 and 3.14) and Git. These
commands are for Windows PowerShell. On macOS or Linux, use
`source venv/bin/activate` instead of the activate line.

```powershell
git clone https://github.com/Chiranjeevi96/RoboWatch.git
cd RoboWatch
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python seed_demo.py
streamlit run app.py
```

What each step does:

| Command | What it does |
| --- | --- |
| `python -m venv venv` | Creates a private folder of Python packages for this project. |
| `.\venv\Scripts\Activate.ps1` | Switches the terminal to use that folder. `(venv)` appears in the prompt. |
| `pip install -r requirements.txt` | Installs pytest, scikit-learn and Streamlit. |
| `python seed_demo.py` | Fills `data/dashboard.db` with 4 robots, 160 readings and 4 alerts (2 of them found by the model). |
| `streamlit run app.py` | Starts the dashboard at <http://localhost:8501>. |

**First visit:** the dashboard has no users yet, so it shows a setup page where
you create the first administrator (password of at least 8 characters). Sign
in, then use the **Users** page to add operators.

To start over with fresh demo data, stop the dashboard and run
`python seed_demo.py --fresh`. This also deletes the users.

## If something goes wrong on Windows

- **`python` is not recognized.** Python is installed but its folder is not
  on your PATH. Install Python from <https://www.python.org/downloads/> with
  "Add python.exe to PATH" ticked, or try `py -m venv venv` instead of
  `python -m venv venv`. Then open a new terminal.
- **"Running scripts is disabled on this system"** when you activate the
  environment. PowerShell blocks script files by default. Run this once, then
  activate again:
  `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`
- **`pytest` or `streamlit` is not recognized.** The environment is not
  active. The prompt should start with `(venv)`; if it does not, run
  `.\venv\Scripts\Activate.ps1` again.

## Tests

```powershell
pytest
```

254 tests, about 40 seconds. They cover each module on its own, the demo
scripts, the Streamlit app (with Streamlit's headless `AppTest`), and one
end-to-end test that follows a robot report all the way to the dashboard
rows. While building the project I also broke the code on purpose in many
places to check that the tests notice; the tests were tightened wherever a
break slipped through.

## Demo scripts

Small scripts that show one part at a time. Run them from the project
folder, for example `python demo_alerts.py`.

| Script | Shows |
| --- | --- |
| `demo.py` | A tiny fleet and its current status. |
| `demo_alerts.py` | Rule-based alerts, most urgent first. |
| `demo_storage.py` | Saving a run to SQLite and loading it back after a "restart". |
| `demo_auth.py` | Registering users, wrong passwords, account lockout. |
| `demo_access.py` | Roles and permissions, and the log that cannot be rewritten. |
| `demo_ml.py` | Training the model and catching faults the rules miss. |
| `compare_models.py` | The model comparison described below (about 10 to 30 seconds). |

`demo_storage.py` uses `data/robowatch.db` and deletes it on every run. The
dashboard uses its own file, `data/dashboard.db`, so the two never collide.
To point the dashboard at another file, set the `ROBOWATCH_DB` environment
variable (in PowerShell: `$env:ROBOWATCH_DB = "data\other.db"`).

## How it fits together

```mermaid
flowchart LR
    SIM["simulation.py<br/>fake robot readings"] --> MON["alerts.py<br/>Monitor"]
    MON -->|"1. rules"| RULES["limits and z-score"]
    MON -->|"2. only if no rule fired"| ML["ml.py<br/>EllipticEnvelope"]
    MON --> DB[("SQLite<br/>readings, alerts,<br/>users, activity log")]
    AUTH["auth.py and access.py<br/>login, roles, permissions"] --> DB
    DB --> DASH["dashboard.py<br/>table rows for the screen"]
    DASH --> APP["app.py<br/>Streamlit web app"]
    AUTH --> APP
```

| Module | Job |
| --- | --- |
| `robowatch/models.py` | `Reading`, `Robot` and `Fleet`. |
| `robowatch/simulation.py` | Realistic fake data, with faults injected on purpose. |
| `robowatch/alerts.py` | `Monitor`: the rules, the z-score check and the alert heap. |
| `robowatch/ml.py` | `AnomalyModel`: training, feature extraction, `unusual_pattern` alerts. |
| `robowatch/storage.py` | SQLite access, transactions, the append-only activity log. |
| `robowatch/passwords.py` | scrypt hashing and checking. |
| `robowatch/auth.py` | Registration, login, lockout. |
| `robowatch/access.py` | Roles, permissions and the actions that need them. |
| `robowatch/dashboard.py` | Turns stored data into table rows for the screen. |
| `robowatch/errors.py`, `logging_setup.py` | A small error hierarchy and file logging. |
| `app.py` | The Streamlit app: setup, sign-in, four pages. |
| `seed_demo.py` | Creates demo data for the dashboard. |

## Choosing the model by measuring

I did not pick the model by name. `compare_models.py` tests four
scikit-learn detectors on simulated data and prints two tables. Anyone can
reproduce the numbers with `python compare_models.py`.

**Method.** Each model is trained on 3,920 readings from 20 healthy runs
(4 robots, 50 rounds each). Faults are made by taking real healthy readings
from separate runs and making them worse: "drain 8" means the battery fell
8 points more than normal, "heat 8" means 8 C hotter, and the last two
columns combine both. There are 300 planted readings per fault type.

**Table 1: faults caught (%) when every model is set to the same false-alarm
rate** (about 0.25 per run of roughly 200 healthy readings; the threshold is
calibrated on 40 separate healthy runs and checked on 60 more).

| Model | False alarms per run | drain 8 | drain 16 | heat 8 | heat 13 | heat 6 + drain 6 | heat 4 + drain 5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| IsolationForest | 0.48 | 10 | 10 | 8 | 13 | 61 | 34 |
| LocalOutlierFactor | 0.15 | 100 | 100 | 1 | 26 | 95 | 80 |
| OneClassSVM | 0.27 | 100 | 100 | 32 | 86 | 100 | 99 |
| **EllipticEnvelope** | 0.23 | 100 | 100 | 28 | 86 | 100 | 99 |

**Table 2: false alarms per run at each model's own decision boundary**, when
each is told to treat 0.2% of healthy readings as unusual (about 0.4 per
run).

| Model | Expected | Raised |
| --- | ---: | ---: |
| IsolationForest | 0.39 | 0.57 |
| LocalOutlierFactor | 0.39 | 0.42 |
| OneClassSVM | 0.39 | **56.78** |
| **EllipticEnvelope** | 0.39 | 0.33 |

**What this showed.**

- Isolation Forest missed most sudden battery drains (10% caught).
- With the thresholds calibrated, OneClassSVM and EllipticEnvelope catch the
  most faults, with almost the same scores.
- Only EllipticEnvelope also keeps its promise: asked for about 0.4 false
  alarms per run it raised 0.33, while OneClassSVM raised about 57. A model
  whose strictness setting predicts the real false-alarm rate is much easier
  to run in practice, so EllipticEnvelope was chosen.
- A heat-only rise of 8 C is hard for every model (at most 32% caught).

The data is simulated, so these numbers describe how the models behave on
this data, not how they would behave on real robots. The model choice and its
settings (such as the 0.2% strictness) are a starting point, not final
values. During an actual deployment the same comparison would be repeated on
real robot data, and the exact parameters checked then.

## Limitations

- The robot data is simulated, and the limits, thresholds and model settings
  are example values. A real version would read from the robots and check
  the exact parameters during deployment.
- There is no change-password or reset-password page, and a signed-in
  session does not expire by itself.
- The model is trained once on simulated healthy data. A real system would
  retrain on a schedule and track how well it performs.
- SQLite and a single Streamlit process suit a small fleet, not a large one.
- The tests drive the app with Streamlit's `AppTest`; there are no tests
  that click through a real browser.

## Future upgrades

Ideas for where this could go. None of them is built yet.

- **A real data feed.** Read live temperature and battery values from the
  robots (for example through MQTT or a REST API) instead of the simulation,
  and add more signals such as motor current or vibration.
- **Notifications.** Send an email or a chat message when a critical alert is
  raised, so nobody has to watch the dashboard.
- **Alert handling.** Let operators acknowledge an alert, add a note and mark
  it resolved, with each step written to the activity log.
- **Better sign-in.** Change-password and reset-password pages, sessions that
  expire, and two-factor login.
- **Model care.** Retrain the model on a schedule from real healthy data,
  keep every trained version, and track how many alerts turn out to be real.
- **A bigger database.** Move from SQLite to PostgreSQL when many users or a
  large fleet need to work at the same time.
- **Easier deployment.** A Docker image, HTTPS in front of the dashboard, and
  settings read from environment variables.
- **Automatic checks.** A GitHub Actions workflow that runs `pytest` on every
  push.

## Project layout

```text
RoboWatch/
|-- app.py                 Streamlit dashboard
|-- seed_demo.py           demo data for the dashboard
|-- compare_models.py      model comparison (reproducible)
|-- demo*.py               one small demo per feature
|-- robowatch/             the package (modules in the table above)
|-- tests/                 254 pytest tests
|-- docs/                  README screenshot
|-- requirements.txt
`-- pytest.ini
```
