"""A small, fast run of the model comparison, to keep the script working.

The real numbers in the README come from `python compare_models.py`, which
uses bigger sizes. Here the sizes are tiny, so only the shape of the
result is checked, not the exact percentages.
"""
import numpy as np

import compare_models

SMALL = dict(train_runs=3, validation_runs=5, test_runs=4, faults_each=20)
MODELS = ["IsolationForest", "LocalOutlierFactor", "OneClassSVM",
          "EllipticEnvelope"]


def test_compare_returns_one_row_per_model_in_both_tables():
    same_rate, own_boundary = compare_models.compare(**SMALL)
    assert [row["model"] for row in same_rate] == MODELS
    assert [row["model"] for row in own_boundary] == MODELS
    for row in same_rate:
        assert set(row["caught"]) == set(compare_models.FAULTS)
        assert all(0 <= share <= 100 for share in row["caught"].values())
        assert row["false_alarms"] >= 0
    assert all(row["raised"] >= 0 for row in own_boundary)


def test_false_alarms_are_rare_events_not_most_of_the_readings():
    """Each run has about 196 healthy readings; nearly none may be flagged."""
    same_rate, own_boundary = compare_models.compare(**SMALL)
    for row in same_rate:
        assert row["false_alarms"] < 20, row["model"]
    for row in own_boundary:
        if row["model"] != "OneClassSVM":   # its own boundary is far too wide
            assert row["raised"] < 20, row["model"]


def test_a_big_battery_drain_is_caught_more_often_than_a_small_heat_rise():
    same_rate, _ = compare_models.compare(**SMALL)
    row = next(r for r in same_rate if r["model"] == "EllipticEnvelope")
    assert row["caught"]["drain 16"] > row["caught"]["heat 8"]


def test_the_report_prints_both_tables(capsys):
    compare_models.main(**SMALL)
    output = capsys.readouterr().out
    assert "Table 1" in output and "Table 2" in output
    for name in MODELS:
        assert output.count(name) == 2          # once in each table


def test_fault_rows_make_readings_worse_by_the_requested_amount():
    pool = compare_models.healthy_runs([1, 2])
    plain = compare_models.fault_rows(pool, 50, 0, 0, seed=5)
    hotter = compare_models.fault_rows(pool, 50, 10, 0, seed=5)
    drained = compare_models.fault_rows(pool, 50, 0, 7, seed=5)
    assert np.allclose(hotter[:, 0] - plain[:, 0], 10)
    assert (hotter[:, 1] == plain[:, 1]).all()
    assert (drained[:, 0] == plain[:, 0]).all()
    # a battery drop is never below zero, so where the plain row had a real
    # drop, the extra drain adds exactly its amount
    dropping = plain[:, 1] > 0
    assert dropping.any()
    assert np.allclose(drained[dropping, 1], plain[dropping, 1] + 7)
