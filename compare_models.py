"""Compare four scikit-learn anomaly detectors on simulated fleet data.

    python compare_models.py

This is how the model used by RoboWatch (EllipticEnvelope, in
robowatch/ml.py) was chosen: by measuring instead of guessing. Each model
is asked two questions.

Table 1: at the SAME false-alarm rate, how many faults does it catch?
    Every model's alarm threshold is calibrated on separate healthy runs, so
    that all of them raise about 0.25 false alarms per run of ~200 healthy
    readings. The columns show the share of planted faults that were caught.
    "drain 8" means the battery fell 8 points more than normal; "heat 8"
    means the temperature was 8 C higher than normal.

Table 2: at its OWN decision boundary, how many false alarms does it raise?
    Each model is asked to treat 0.2% of healthy readings as unusual. A
    model that promises 0.4 false alarms per run but raises 50 cannot be
    trusted without extra tuning.

Everything is simulated, so the numbers say how the models behave on this
data, not how they would behave on real robots. The run takes about half a
minute.
"""
import random
import warnings

import numpy as np
from sklearn.covariance import EllipticEnvelope
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import OneClassSVM

from robowatch.alerts import Monitor
from robowatch.ml import extract_features
from robowatch.models import Fleet
from robowatch.simulation import run_simulation

LABELS = ["R1", "R2", "R3", "R4"]
TARGET_FALSE_ALARMS = 0.25      # per run of about 200 healthy readings
CONTAMINATION = 0.002           # the share each model may call unusual
# fault name: (extra temperature, extra battery drop) added to a healthy reading
FAULTS = {
    "drain 8": (0, 8),
    "drain 16": (0, 16),
    "heat 8": (8, 0),
    "heat 13": (13, 0),
    "heat 6+drain 6": (6, 6),
    "heat 4+drain 5": (4, 5),
}


def healthy_run(seed, rounds=50):
    """One simulated healthy run: a list with one reading list per robot."""
    fleet = Fleet()
    for label in LABELS:
        fleet.add_robot(label)
    run_simulation(Monitor(fleet), rounds=rounds, seed=seed)
    return [robot.readings for robot in fleet.robots.values()]


def healthy_runs(seeds):
    return [healthy_run(seed) for seed in seeds]


def feature_rows(histories):
    """The model's inputs: [temperature, battery drop] for every reading
    that has a previous one."""
    return np.array([extract_features(previous, current)
                     for readings in histories
                     for previous, current in zip(readings, readings[1:])],
                    dtype=float)


def fault_rows(pool, count, extra_temperature, extra_drain, seed):
    """`count` healthy readings from `pool`, each made worse on purpose."""
    rng = random.Random(seed)
    rows = []
    for _ in range(count):
        readings = rng.choice(rng.choice(pool))
        k = rng.randrange(15, len(readings))
        previous, current = readings[k - 1], readings[k]
        drop = previous.battery_level - current.battery_level + extra_drain
        rows.append([current.temperature + extra_temperature, max(drop, 0)])
    return np.array(rows, dtype=float)


def make_models(contamination=CONTAMINATION):
    """The four candidates, each as a function that builds a fresh model."""
    return {
        "IsolationForest": lambda: IsolationForest(
            n_estimators=200, contamination=contamination, random_state=42),
        "LocalOutlierFactor": lambda: make_pipeline(
            StandardScaler(),
            LocalOutlierFactor(n_neighbors=60, novelty=True,
                               contamination=contamination)),
        "OneClassSVM": lambda: make_pipeline(
            StandardScaler(), OneClassSVM(nu=contamination, gamma="scale")),
        "EllipticEnvelope": lambda: make_pipeline(
            StandardScaler(),
            EllipticEnvelope(contamination=contamination, random_state=42)),
    }


def compare(train_runs=20, validation_runs=40, test_runs=60,
            faults_each=300):
    """Run both measurements. Returns (table 1 rows, table 2 rows)."""
    train = feature_rows([h for run in healthy_runs(range(1, train_runs + 1))
                          for h in run])
    validation = healthy_runs(range(2000, 2000 + validation_runs))
    test = healthy_runs(range(1000, 1000 + test_runs))
    pool = healthy_runs(range(5000, 5000 + test_runs))
    faults = {name: fault_rows(pool, faults_each, *extra, seed=11)
              for name, extra in FAULTS.items()}
    readings_per_run = len(feature_rows(test[0]))

    same_rate, own_boundary = [], []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for name, build in make_models().items():
            model = build().fit(train)

            # Table 1: calibrate the threshold on validation runs.
            scores = np.concatenate([model.score_samples(feature_rows(run))
                                     for run in validation])
            allowed = max(round(TARGET_FALSE_ALARMS * validation_runs), 1)
            threshold = np.sort(scores)[allowed]
            false_alarms = np.mean([
                (model.score_samples(feature_rows(run)) < threshold).sum()
                for run in test])
            caught = {fault: 100 * np.mean(model.score_samples(rows)
                                           < threshold)
                      for fault, rows in faults.items()}
            same_rate.append({"model": name,
                              "false_alarms": float(false_alarms),
                              "caught": caught})

            # Table 2: the model's own decision boundary.
            raised = np.mean([(model.predict(feature_rows(run)) == -1).sum()
                              for run in test])
            own_boundary.append({"model": name,
                                 "expected": CONTAMINATION * readings_per_run,
                                 "raised": float(raised)})
    return same_rate, own_boundary


def main(**sizes):
    same_rate, own_boundary = compare(**sizes)
    print("Table 1: share of planted faults caught (%), with every model "
          f"set to about {TARGET_FALSE_ALARMS} false alarms per run")
    header = "".join(f"{name:>16}" for name in FAULTS)
    print(f"{'model':<20}{'false alarms':>13}{header}")
    for row in same_rate:
        cells = "".join(f"{row['caught'][name]:>16.0f}" for name in FAULTS)
        print(f"{row['model']:<20}{row['false_alarms']:>13.2f}{cells}")
    print()
    print("Table 2: false alarms per run of about 200 healthy readings, at "
          "each model's own decision boundary")
    print(f"{'model':<20}{'expected':>10}{'raised':>10}")
    for row in own_boundary:
        print(f"{row['model']:<20}{row['expected']:>10.2f}"
              f"{row['raised']:>10.2f}")


if __name__ == "__main__":
    main()
