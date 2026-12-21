"""Realistic fake robot data, with faults injected on purpose."""
import random
from datetime import datetime, timedelta

START = datetime(2026, 1, 1, 8, 0, 0)
SECONDS_PER_ROUND = 5


def run_simulation(monitor, rounds=50, faults=None, seed=None):
    """Make every robot in the monitor's fleet report `rounds` times.

    Healthy robots hover around 55 C and drain their battery steadily.
    `faults` injects problems on purpose, for example
    {("R3", 20): {"temperature": 92.0}} means: in round 20, robot R3
    reports a temperature of 92.0 instead of a normal one.
    """
    if seed is not None:
        random.seed(seed)
    faults = faults or {}
    labels = list(monitor.fleet.robots)
    drain = {label: random.uniform(1.0, 2.0) for label in labels}

    for round_number in range(rounds):
        when = START + timedelta(seconds=SECONDS_PER_ROUND * round_number)
        timestamp = when.strftime("%Y-%m-%d %H:%M:%S")
        for label in labels:
            temperature = round(random.gauss(55, 3), 1)
            battery = 100 - drain[label] * round_number + random.uniform(-1, 1)
            battery = max(0, min(100, round(battery)))
            fault = faults.get((label, round_number), {})
            temperature = fault.get("temperature", temperature)
            battery = fault.get("battery_level", battery)
            monitor.report(label, temperature, battery, timestamp)
