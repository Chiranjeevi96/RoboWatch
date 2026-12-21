import pytest

import seed_demo
from robowatch.dashboard import fleet_status
from robowatch.storage import Storage


@pytest.fixture
def db_file(tmp_path, monkeypatch):
    path = tmp_path / "data" / "seed.db"
    monkeypatch.setenv("ROBOWATCH_DB", str(path))
    return path


def test_the_seed_script_creates_a_small_fleet_with_alerts(db_file, capsys):
    assert seed_demo.main([]) == 0
    output = capsys.readouterr().out
    assert "4 robots, 160 readings, 4 alerts (2 found by the model)" in output
    assert "streamlit run app.py" in output

    storage = Storage(str(db_file))
    try:
        statuses = {row["Robot"]: row["Status"]
                    for row in fleet_status(storage)}
        assert statuses == {"R1": "WARNING", "R2": "CRITICAL",
                            "R3": "OK", "R4": "OK"}
        kinds = sorted(alert.kind for alert in storage.get_alerts())
        assert kinds == ["high_temperature", "unusual_pattern",
                         "unusual_pattern", "unusual_temperature"]
        assert storage.list_users() == []       # the dashboard makes the admin
        adders = {e.actor for e in storage.get_activity(action="robot_added")}
        assert adders == {"seed_demo"}
    finally:
        storage.close()


def test_the_seed_script_refuses_to_overwrite_unless_told_to(db_file, capsys):
    assert seed_demo.main([]) == 0
    capsys.readouterr()
    assert seed_demo.main([]) == 1
    assert "--fresh" in capsys.readouterr().out

    assert seed_demo.main(["--fresh"]) == 0
    storage = Storage(str(db_file))
    try:
        assert storage.count_readings() == 160     # replaced, not doubled
    finally:
        storage.close()
