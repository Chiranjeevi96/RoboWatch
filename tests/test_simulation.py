from robowatch.alerts import CRITICAL, Monitor
from robowatch.models import Fleet
from robowatch.simulation import run_simulation


def make_monitor(labels=("R1", "R2", "R3")):
    fleet = Fleet()
    for label in labels:
        fleet.add_robot(label)
    return Monitor(fleet)


def test_every_robot_reports_every_round():
    monitor = make_monitor()
    run_simulation(monitor, rounds=10, seed=1)
    for robot in monitor.fleet.robots.values():
        assert len(robot.readings) == 10


def test_same_seed_gives_same_readings():
    def run():
        monitor = make_monitor()
        run_simulation(monitor, rounds=20, seed=42)
        robot = monitor.fleet.robots["R2"]
        return [(r.temperature, r.battery_level) for r in robot.readings]

    assert run() == run()


def test_timestamps_move_forward():
    monitor = make_monitor(("R1",))
    run_simulation(monitor, rounds=3, seed=1)
    stamps = [r.timestamp for r in monitor.fleet.robots["R1"].readings]
    assert stamps == ["2026-01-01 08:00:00", "2026-01-01 08:00:05",
                      "2026-01-01 08:00:10"]


def test_battery_drains_and_stays_in_range():
    monitor = make_monitor(("R1",))
    run_simulation(monitor, rounds=50, seed=1)
    levels = [r.battery_level for r in monitor.fleet.robots["R1"].readings]
    assert all(0 <= level <= 100 for level in levels)
    assert levels[-1] < levels[0]


def test_injected_fault_raises_a_critical_alert():
    monitor = make_monitor()
    faults = {("R3", 12): {"temperature": 95.0}}
    run_simulation(monitor, rounds=20, faults=faults, seed=7)
    top = monitor.queue.pop()
    assert top.severity == CRITICAL
    assert top.robot_label == "R3"
    assert top.kind == "high_temperature"
