"""Machine-learning anomaly detection, using scikit-learn.

The fixed rules in alerts.py catch problems we thought of in advance (too
hot, battery nearly empty). The model watches for what the rules miss: a
reading whose COMBINATION of values is unusual for this fleet, such as a
battery that suddenly drains while the level is still healthy.

How it works, in short (unsupervised learning):
  * We never label readings as "good" or "bad". We only show the model the
    history of normal behaviour.
  * It learns the typical region of (temperature, battery drop) as an
    ellipse. A new reading far outside that ellipse is called unusual.

Why EllipticEnvelope? On simulated fleet data I measured four models at the
same false-alarm rate (about 0.25 per 200 readings):
    Isolation Forest   caught 10% of sudden battery drains
    Local Outlier Fct  caught 100% of drains but only 26% of +13 C spikes
    One-Class SVM      caught most faults, but at its own boundary it raised
                       57 false alarms per 200 readings when asked for 0.4
    Elliptic Envelope  caught 100% of drains, 86% of +13 C spikes, 100% of
                       temperature+battery combinations; and its strictness
                       setting predicts the real false-alarm rate
Run compare_models.py to reproduce these numbers. With less than about 500
rows of history it is unstable, so we ask for MIN_TRAINING_ROWS.
"""
import logging
import warnings

from sklearn.covariance import EllipticEnvelope
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from robowatch.alerts import WARNING, Alert
from robowatch.errors import TrainingDataError

logger = logging.getLogger(__name__)

# The share of healthy readings the model may call unusual. 0.002 gave about
# 0.4 false alarms per 200 healthy readings when measured on fresh data.
CONTAMINATION = 0.002
MIN_TRAINING_ROWS = 1000
FEATURE_NAMES = ("temperature", "battery_drop")


def extract_features(previous, current):
    """The numbers the model looks at: [temperature, battery drop].

    The battery drop is how much the level fell since the previous reading.
    A rise (the robot was charged) counts as 0, because charging is normal.
    """
    drop = max(previous.battery_level - current.battery_level, 0)
    return [float(current.temperature), float(drop)]


class AnomalyModel:
    """Learns what healthy readings look like, then flags unusual ones."""

    def __init__(self, estimator=None, contamination=CONTAMINATION,
                 min_rows=MIN_TRAINING_ROWS):
        # `estimator` lets you try another scikit-learn model: anything with
        # fit(rows) and predict(rows) returning -1 for "unusual".
        self._estimator = estimator
        self.contamination = contamination
        self.min_rows = min_rows
        self.model = None           # set by fit()
        self.rows_used = 0

    @property
    def trained(self):
        return self.model is not None

    def fit(self, histories):
        """Train on healthy history.

        `histories` is a list with one list of Readings per robot, each
        oldest first. Returns the number of training rows used. Raises
        TrainingDataError if there is too little (or unusable) data, and
        leaves any earlier training untouched in that case.
        """
        rows = []
        for readings in histories:
            for previous, current in zip(readings, readings[1:]):
                rows.append(extract_features(previous, current))
        if len(rows) < self.min_rows:
            raise TrainingDataError(
                f"need at least {self.min_rows} rows of history to train, "
                f"got {len(rows)}")
        for column, name in enumerate(FEATURE_NAMES):
            values = {row[column] for row in rows}
            if len(values) < 2:
                raise TrainingDataError(
                    f"{name} never changes in the history, so there is "
                    f"nothing to learn from")

        estimator = self._estimator or make_pipeline(
            StandardScaler(),
            EllipticEnvelope(contamination=self.contamination,
                             random_state=42))
        try:
            with warnings.catch_warnings():
                # scikit-learn only WARNS when the data is degenerate (for
                # example, one feature is a copy of the other) and then
                # hands back a useless model. We refuse it instead.
                warnings.simplefilter("error")
                estimator.fit(rows)
        except (UserWarning, ValueError) as error:
            raise TrainingDataError(
                f"the history cannot be used for training: {error}") from None
        self.model = estimator
        self.rows_used = len(rows)
        logger.info("Anomaly model trained on %d rows", len(rows))
        return len(rows)

    def fit_fleet(self, fleet):
        """Train on every robot's readings stored in a Fleet."""
        return self.fit([robot.readings for robot in fleet.robots.values()])

    def is_unusual(self, previous, current):
        """True if this reading looks unusual. False if the model is not
        trained yet or there is no earlier reading to compare with."""
        if not self.trained or previous is None:
            return False
        return bool(self.model.predict(
            [extract_features(previous, current)])[0] == -1)

    def check(self, robot_label, previous, current):
        """An Alert if the reading is unusual, else None."""
        if not self.is_unusual(previous, current):
            return None
        _, drop = extract_features(previous, current)
        return Alert(
            robot_label, "unusual_pattern", WARNING,
            f"unusual pattern: temperature {current.temperature} C with a "
            f"battery drop of {drop:g}% since the last reading",
            current.timestamp)
