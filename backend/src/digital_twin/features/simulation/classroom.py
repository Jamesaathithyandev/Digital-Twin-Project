"""Shared synthetic episodes for classroom playback and on-demand analysis."""

from digital_twin.features import simulation


START = "2026-01-01T00:00:00Z"
DURATION = 24
CHANNELS = ("rpm", "temperature", "vibration", "current")


def scenario_generators():
    common = dict(start_time=START, duration_seconds=DURATION, seed=42)
    return {
        "normal": simulation.HealthyMotorGenerator(simulation.HealthyGeneratorConfig(**common)),
        "heat": simulation.OverheatingScenarioGenerator(simulation.OverheatingScenarioConfig(**common)),
        "load": simulation.MechanicalOverloadScenarioGenerator(simulation.MechanicalOverloadScenarioConfig(**common)),
        "imbalance": simulation.RotorImbalanceScenarioGenerator(simulation.RotorImbalanceScenarioConfig(**common)),
        "bearing": simulation.BearingDegradationScenarioGenerator(simulation.BearingDegradationScenarioConfig(**common)),
        "dropout": simulation.SensorMalfunctionScenarioGenerator(
            simulation.SensorMalfunctionScenarioConfig(
                **common, dropout_channel="temperature", dropout_start_seconds=10, dropout_end_seconds=19
            )
        ),
        "stall": simulation.MotorStallScenarioGenerator(simulation.MotorStallScenarioConfig(**common)),
    }
