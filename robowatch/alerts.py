"""Detect abnormal readings and keep the most urgent alert first."""
import heapq
import itertools
from statistics import mean, stdev

# Severity levels: a bigger number is more urgent.
WARNING = 1
CRITICAL = 2

# Rule 1: fixed limits.
TEMP_WARNING = 70
TEMP_CRITICAL = 80
BATTERY_WARNING = 20
BATTERY_CRITICAL = 10

# Rule 2: "unusual for this robot" (z-score).
# Chosen by measuring on simulated data: with only a few past readings the
# average and spread are unreliable and cause false alarms, so we wait for
# 15 readings and use a 3.5 limit (about 0.3 false alarms per 200 healthy
# readings, while still catching a robot running 13 C above its normal).
Z_LIMIT = 3.5       # how many standard deviations counts as unusual
MIN_HISTORY = 15    # need at least this many past readings to judge
WINDOW = 50         # only look at the most recent readings


class Alert:
    """One problem found in one reading."""

    def __init__(self, robot_label, kind, severity, message, timestamp):
        self.robot_label = robot_label
        self.kind = kind
        self.severity = severity
        self.message = message
        self.timestamp = timestamp

    def __str__(self):
        level = "CRITICAL" if self.severity == CRITICAL else "WARNING"
        return (f"[{level}] {self.robot_label} @ {self.timestamp}: "
                f"{self.message}")


def z_score(value, history):
    """How many standard deviations `value` is from the average of `history`.

    Returns None when there is too little history or no variation at all,
    because the score is not meaningful then.
    """
    if len(history) < MIN_HISTORY:
        return None
    spread = stdev(history)
    if spread == 0:
        return None
    return (value - mean(history)) / spread


def check_reading(robot_label, reading, past_temperatures=()):
    """Return a list of Alerts for one new reading (empty list = healthy)."""
    alerts = []
    temp = reading.temperature
    battery = reading.battery_level
    when = reading.timestamp

    if temp >= TEMP_CRITICAL:
        alerts.append(Alert(robot_label, "high_temperature", CRITICAL,
                            f"temperature {temp} C is at or above "
                            f"{TEMP_CRITICAL} C", when))
    elif temp >= TEMP_WARNING:
        alerts.append(Alert(robot_label, "high_temperature", WARNING,
                            f"temperature {temp} C is at or above "
                            f"{TEMP_WARNING} C", when))

    if battery <= BATTERY_CRITICAL:
        alerts.append(Alert(robot_label, "low_battery", CRITICAL,
                            f"battery {battery}% is at or below "
                            f"{BATTERY_CRITICAL}%", when))
    elif battery <= BATTERY_WARNING:
        alerts.append(Alert(robot_label, "low_battery", WARNING,
                            f"battery {battery}% is at or below "
                            f"{BATTERY_WARNING}%", when))

    z = z_score(temp, list(past_temperatures))
    if z is not None and abs(z) >= Z_LIMIT:
        alerts.append(Alert(robot_label, "unusual_temperature", WARNING,
                            f"temperature {temp} C is {z:+.1f} standard "
                            f"deviations from this robot's recent average",
                            when))
    return alerts


class AlertQueue:
    """Holds alerts and always hands back the most urgent one first."""

    def __init__(self):
        self._heap = []
        self._counter = itertools.count()

    def push(self, alert):
        # heapq is a min-heap (smallest comes out first), so we store the
        # severity as a negative number: the most severe comes out first.
        # The counter breaks ties (equal severity: oldest first) and stops
        # Python from ever having to compare two Alert objects.
        heapq.heappush(self._heap,
                       (-alert.severity, next(self._counter), alert))

    def pop(self):
        """Remove and return the most urgent alert, or None if empty."""
        if not self._heap:
            return None
        return heapq.heappop(self._heap)[2]

    def peek(self):
        """Look at the most urgent alert without removing it."""
        if not self._heap:
            return None
        return self._heap[0][2]

    def __len__(self):
        return len(self._heap)


class Monitor:
    """Watches a fleet: every new reading is checked and alerts are queued."""

    def __init__(self, fleet, storage=None):
        self.fleet = fleet
        self.storage = storage      # optional: where to save everything
        self.queue = AlertQueue()
        self.history = []   # every alert ever raised, in order

    def report(self, label, temperature=None, battery_level=None,
               timestamp=None):
        """Have a robot report a reading, check it, queue any alerts."""
        robot = self.fleet.robots[label]
        # Judge the new reading against the history BEFORE it is added,
        # so the reading is not compared with itself.
        past = [r.temperature for r in robot.readings][-WINDOW:]
        reading = robot.report_reading(temperature, battery_level, timestamp)
        alerts = check_reading(label, reading, past)
        for alert in alerts:
            self.queue.push(alert)
            self.history.append(alert)
        if self.storage is not None:
            # The reading and its alerts are saved together or not at all.
            with self.storage.transaction():
                self.storage.save_reading(label, reading)
                for alert in alerts:
                    self.storage.save_alert(alert)
        return alerts
