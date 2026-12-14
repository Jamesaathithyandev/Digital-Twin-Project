"""Simulation and replay feature package.

CDT Stage 04 (Document 008 §8 & Document 032 Stage 04).
"""

from digital_twin.features.simulation.bearing import (
    BearingDegradationScenarioConfig,
    BearingDegradationScenarioGenerator,
    generate_bearing_degradation_stream,
)
from digital_twin.features.simulation.generator import (
    HealthyGeneratorConfig,
    HealthyMotorGenerator,
    generate_healthy_stream,
)
from digital_twin.features.simulation.imbalance import (
    RotorImbalanceScenarioConfig,
    RotorImbalanceScenarioGenerator,
    generate_rotor_imbalance_stream,
)
from digital_twin.features.simulation.malfunction import (
    SensorMalfunctionScenarioConfig,
    SensorMalfunctionScenarioGenerator,
    generate_sensor_malfunction_stream,
)
from digital_twin.features.simulation.overheating import (
    OverheatingScenarioConfig,
    OverheatingScenarioGenerator,
    ScenarioEpisode,
    generate_overheating_stream,
)
from digital_twin.features.simulation.overload import (
    MechanicalOverloadScenarioConfig,
    MechanicalOverloadScenarioGenerator,
    generate_mechanical_overload_stream,
)
from digital_twin.features.simulation.replay import (
    ControlledReplayFixture,
    ReplayReading,
)
from digital_twin.features.simulation.stall import (
    MotorStallScenarioConfig,
    MotorStallScenarioGenerator,
    generate_motor_stall_stream,
)

__all__ = [
    "BearingDegradationScenarioConfig",
    "BearingDegradationScenarioGenerator",
    "ControlledReplayFixture",
    "HealthyGeneratorConfig",
    "HealthyMotorGenerator",
    "MechanicalOverloadScenarioConfig",
    "MechanicalOverloadScenarioGenerator",
    "MotorStallScenarioConfig",
    "MotorStallScenarioGenerator",
    "OverheatingScenarioConfig",
    "OverheatingScenarioGenerator",
    "ReplayReading",
    "RotorImbalanceScenarioConfig",
    "RotorImbalanceScenarioGenerator",
    "ScenarioEpisode",
    "SensorMalfunctionScenarioConfig",
    "SensorMalfunctionScenarioGenerator",
    "generate_bearing_degradation_stream",
    "generate_healthy_stream",
    "generate_mechanical_overload_stream",
    "generate_motor_stall_stream",
    "generate_overheating_stream",
    "generate_rotor_imbalance_stream",
    "generate_sensor_malfunction_stream",
]
