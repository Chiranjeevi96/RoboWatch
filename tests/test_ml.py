import logging
import warnings

import pytest

from robowatch.alerts import WARNING, Monitor
from robowatch.errors import TrainingDataError
from robowatch.ml import (MIN_TRAINING_ROWS, AnomalyModel, extract_features)
from robowatch.models import Fleet, Reading
from robowatch.simulation import run_simulation
from robowatch.storage import Storage


def healthy_histories(seeds, robots=4, rounds=50):
    """Lists of readings from healthy simulated robots (one list each)."""
    histories = []
    for seed in seeds:
        fleet = Fleet()
        for number in range(robots):
            fleet.add_robot(f"R{number + 1}")
        run_simulation(Monitor(fleet), rounds=rounds, seed=seed)
        histories.extend(robot.readings for robot in fleet.robots.values())
    return histories


@pytest.fixture(scope="module")
def model():
    """One trained model, shared by the tests that only read from it."""
    trained = AnomalyModel()
    trained.fit(healthy_histories(range(1, 21)))
    return trained


def reading(temperature, battery, stamp="t"):
    return Reading(temperature, battery, stamp)


# --- the numbers the model looks at ---------------------------------------

def test_features_are_temperature_and_battery_drop():
    assert extract_features(reading(50, 80), reading(55.5, 77)) == [55.5, 3.0]


def test_charging_counts_as_no_drop():
    assert extract_features(reading(50, 20), reading(50, 100)) == [50.0, 0.0]


# --- training --------------------------------------------------------------

def test_a_new_model_is_not_trained_and_never_alerts():
    fresh = AnomalyModel()
    assert fresh.trained is False
    assert fresh.is_unusual(reading(55, 80), reading(99, 10)) is False
    assert fresh.check("R1", reading(55, 80), reading(99, 10)) is None


def test_fit_reports_how_many_rows_it_used(model):
    histories = healthy_histories(range(1, 21))
    expected = sum(len(h) - 1 for h in histories)
    assert model.trained is True
    assert model.rows_used == expected
    assert model.rows_used >= MIN_TRAINING_ROWS


def test_too_little_history_is_refused():
    short = AnomalyModel()
    with pytest.raises(TrainingDataError, match=str(MIN_TRAINING_ROWS)):
        short.fit(healthy_histories([1]))      # only 196 rows
    assert short.trained is False


def test_a_failed_training_keeps_the_earlier_model(model):
    keeper = AnomalyModel()
    keeper.fit(healthy_histories(range(1, 7)))
    rows_before = keeper.rows_used
    with pytest.raises(TrainingDataError):
        keeper.fit(healthy_histories([1]))
    assert keeper.trained is True
    assert keeper.rows_used == rows_before


def test_a_value_that_never_changes_is_refused():
    flat = [reading(55.0, 100 - (i % 40), f"t{i}") for i in range(1200)]
    with pytest.raises(TrainingDataError, match="temperature"):
        AnomalyModel().fit([flat])


def test_warnings_from_scikit_learn_become_errors_not_bad_models():
    class Noisy:
        def fit(self, rows):
            warnings.warn("the covariance matrix is not full rank")

    with pytest.raises(TrainingDataError, match="cannot be used"):
        AnomalyModel(estimator=Noisy(), min_rows=2).fit(
            healthy_histories([1], robots=1, rounds=20))


def test_a_different_scikit_learn_model_can_be_plugged_in():
    class AlwaysUnusual:
        def fit(self, rows):
            self.rows = len(rows)

        def predict(self, rows):
            return [-1] * len(rows)

    swapped = AnomalyModel(estimator=AlwaysUnusual(), min_rows=2)
    swapped.fit([[reading(55, 90), reading(55, 88), reading(56, 87)]])
    assert swapped.is_unusual(reading(55, 90), reading(55, 88)) is True


def test_training_twice_on_the_same_data_gives_the_same_model(model):
    twin = AnomalyModel()
    twin.fit(healthy_histories(range(1, 21)))
    for temp in (45, 50, 55, 60, 65):
        for drop in (0, 2, 5, 10):
            prev, cur = reading(55, 80), reading(temp, 80 - drop)
            assert twin.is_unusual(prev, cur) == model.is_unusual(prev, cur)


# --- judging readings ------------------------------------------------------

def test_a_normal_reading_is_not_flagged(model):
    assert model.check("R1", reading(55, 60), reading(56.0, 58)) is None


def test_a_sudden_battery_drain_is_flagged_even_at_a_healthy_level(model):
    alert = model.check("R1", reading(55, 80, "t1"), reading(55, 62, "t2"))
    assert alert is not None
    assert alert.robot_label == "R1"
    assert alert.kind == "unusual_pattern"
    assert alert.severity == WARNING
    assert alert.timestamp == "t2"
    assert "18" in alert.message          # the size of the drop


def test_a_combination_of_two_mild_changes_is_flagged(model):
    # +6 C is not alarming alone, and nor is a 6% drop; together they are.
    assert model.check("R1", reading(55, 60), reading(61.5, 54)) is not None


def test_charging_is_not_flagged(model):
    assert model.check("R1", reading(55, 20), reading(55, 100)) is None


def test_the_first_reading_has_nothing_to_compare_with(model):
    assert model.check("R1", None, reading(55, 60)) is None


def test_healthy_fleets_rarely_raise_false_alarms(model):
    judged = flagged = 0
    for history in healthy_histories(range(1000, 1010)):    # fresh data
        for previous, current in zip(history, history[1:]):
            judged += 1
            flagged += model.is_unusual(previous, current)
    assert judged == 1960
    assert flagged <= 10        # measured: about 4 per 1960; limit is 0.5%


# --- inside the Monitor ----------------------------------------------------

def make_monitor(model=None, storage=None):
    fleet = Fleet()
    fleet.add_robot("R1")
    return Monitor(fleet, storage, model)


def test_monitor_without_a_model_ignores_unusual_patterns():
    monitor = make_monitor()
    monitor.report("R1", 55, 80, "t1")
    assert monitor.report("R1", 55, 62, "t2") == []


def test_monitor_raises_a_model_alert_when_the_rules_see_nothing(model):
    monitor = make_monitor(model)
    assert monitor.report("R1", 55, 80, "t1") == []     # first reading
    alerts = monitor.report("R1", 55, 62, "t2")
    assert [a.kind for a in alerts] == ["unusual_pattern"]
    assert len(monitor.queue) == 1 and len(monitor.history) == 1


def test_model_alerts_are_saved_and_logged_like_any_other(model):
    storage = Storage()
    monitor = make_monitor(model, storage)
    monitor.report("R1", 55, 80, "t1")
    monitor.report("R1", 55, 62, "t2")
    assert [a.kind for a in storage.get_alerts()] == ["unusual_pattern"]
    entry = storage.get_activity(action="alert_raised")[0]
    assert "unusual pattern" in entry.details


def test_when_a_rule_fires_the_model_adds_no_second_alert(model):
    monitor = make_monitor(model)
    monitor.report("R1", 55, 80, "t1")
    alerts = monitor.report("R1", 92.0, 62, "t2")   # hot AND an odd pattern
    assert [a.kind for a in alerts] == ["high_temperature"]


def test_a_broken_model_never_stops_the_monitoring(caplog):
    class Broken:
        def check(self, label, previous, current):
            raise RuntimeError("model exploded")

    monitor = make_monitor(Broken())
    with caplog.at_level(logging.ERROR, logger="robowatch"):
        monitor.report("R1", 55, 80, "t1")
        alerts = monitor.report("R1", 92.0, 62, "t2")
        alerts_quiet = monitor.report("R1", 55, 60, "t3")
    assert [a.kind for a in alerts] == ["high_temperature"]   # rules still work
    assert alerts_quiet == []
    assert len(monitor.fleet.robots["R1"].readings) == 3      # all stored
    assert "model exploded" in caplog.text


def test_a_simulated_battery_drain_is_caught_by_the_model(model):
    fleet = Fleet()
    for label in ("R1", "R2", "R3", "R4"):
        fleet.add_robot(label)
    monitor = Monitor(fleet, model=model)
    # In round 20 R1 reports a battery level far below its normal one.
    run_simulation(monitor, rounds=50, seed=77,
                   faults={("R1", 20): {"battery_level": 40}})
    pattern_alerts = [a for a in monitor.history
                      if a.kind == "unusual_pattern" and a.robot_label == "R1"]
    assert any(a.timestamp == "2026-01-01 08:01:40" for a in pattern_alerts)


def test_a_healthy_simulation_is_quiet_with_the_model_switched_on(model):
    fleet = Fleet()
    for label in ("R1", "R2", "R3", "R4"):
        fleet.add_robot(label)
    monitor = Monitor(fleet, model=model)
    run_simulation(monitor, rounds=50, seed=1500)
    from_model = [a for a in monitor.history if a.kind == "unusual_pattern"]
    assert len(from_model) <= 2     # measured: about 0.4 per 200 readings
