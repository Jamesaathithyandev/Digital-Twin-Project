"""FLT-005 Sensor Malfunction fault scenario generator.

CDT Stage 04 · Checkpoint 04G (Document 008 §8 & Document 032 Stage 04):
- Baseline is the same-seed healthy stream.
- Omits readings from one named channel during a configurable dropout interval [start, end).
- Retains all other readings, including their timestamps, event IDs, and values 100% intact.
- Represents the dropout as missing samples so a valid zero never stands in for missing data.
- Recovers after a dropout that ends within the run, emitting healthy readings again.
- Fault labels ('FLT-005') and interval metadata stay strictly outside telemetry payloads and event IDs.
- Configurations that omit zero samples are safely rejected with ValueError.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from digital_twin.features.simulation.generator import (
    HealthyGeneratorConfig,
    HealthyMotorGenerator,
)
from digital_twin.features.simulation.overheating import ScenarioEpisode
from digital_twin.features.simulation.replay import ReplayReading
from digital_twin.features.telemetry.service import validate_iso_timestamp

VALID_CHANNELS = frozenset({"rpm", "temperature", "vibration", "current"})


@dataclass(frozen=True)
class SensorMalfunctionScenarioConfig:
    """Configuration for deterministic sensor malfunction scenario (FLT-005)."""

    start_time: str
    duration_seconds: float
    dropout_channel: str
    dropout_start_seconds: float
    dropout_end_seconds: float
    reporting_interval_seconds: float = 1.0
    seed: int = 42
    source_id: str = "sensor-sim-01"
    machine_id: Optional[str] = None
    base_rpm: float = 1750.0
    base_temperature: float = 62.0
    base_vibration: float = 2.4
    base_current: float = 9.2

    # Evaluator-only metadata (strictly kept outside telemetry payload)
    scenario_id: str = "FLT-005"
    scenario_name: str = "Sensor Malfunction"

    def __post_init__(self) -> None:
        if self.duration_seconds <= 0:
            raise ValueError(
                f"duration_seconds must be positive, got {self.duration_seconds}"
            )
        if self.reporting_interval_seconds <= 0:
            raise ValueError(
                f"reporting_interval_seconds must be positive, got {self.reporting_interval_seconds}"
            )
        if self.dropout_channel not in VALID_CHANNELS:
            raise ValueError(
                f"dropout_channel must be one of {sorted(VALID_CHANNELS)}, got '{self.dropout_channel}'"
            )
        if self.dropout_start_seconds < 0:
            raise ValueError(
                f"dropout_start_seconds must be non-negative, got {self.dropout_start_seconds}"
            )
        if self.dropout_end_seconds <= self.dropout_start_seconds:
            raise ValueError(
                f"dropout_end_seconds ({self.dropout_end_seconds}) must be strictly greater than "
                f"dropout_start_seconds ({self.dropout_start_seconds})"
            )
        if self.dropout_start_seconds >= self.duration_seconds:
            raise ValueError(
                f"dropout_start_seconds ({self.dropout_start_seconds}) cannot be at or beyond "
                f"duration_seconds ({self.duration_seconds})"
            )
        validate_iso_timestamp(self.start_time)


class SensorMalfunctionScenarioGenerator:
    """Deterministic FLT-005 sensor malfunction scenario generator."""

    def __init__(self, config: SensorMalfunctionScenarioConfig) -> None:
        self.config = config

    def generate(self) -> List[ReplayReading]:
        """Produce an ordered stream of simulated readings for the sensor malfunction scenario.

        - Baseline: exact same healthy generator stream for the identical seed.
        - During the dropout interval [dropout_start_seconds, dropout_end_seconds):
          - Readings for dropout_channel are completely omitted from the stream.
          - Missing samples represent the dropout; no dummy zero or None is emitted.
        - Outside the dropout interval (before start and at/after end):
          - All channels, including dropout_channel, are emitted normally (channel recovery).
        - All other channels retain their exact healthy baseline values, units, timestamps, and IDs.
        - Rejects configurations that omit zero samples in the emitted stream.
        """
        cfg = self.config
        healthy_cfg = HealthyGeneratorConfig(
            start_time=cfg.start_time,
            duration_seconds=cfg.duration_seconds,
            reporting_interval_seconds=cfg.reporting_interval_seconds,
            seed=cfg.seed,
            source_id=cfg.source_id,
            machine_id=cfg.machine_id,
            base_rpm=cfg.base_rpm,
            base_temperature=cfg.base_temperature,
            base_vibration=cfg.base_vibration,
            base_current=cfg.base_current,
        )

        healthy_readings = HealthyMotorGenerator(healthy_cfg).generate()
        readings: List[ReplayReading] = []
        steps = len(healthy_readings) // 4
        omitted_count = 0

        for step in range(steps):
            elapsed = step * cfg.reporting_interval_seconds
            step_readings = healthy_readings[step * 4 : (step + 1) * 4]

            is_in_dropout_interval = (
                cfg.dropout_start_seconds <= elapsed < cfg.dropout_end_seconds
            )

            for r in step_readings:
                if is_in_dropout_interval and r.channel == cfg.dropout_channel:
                    # Omit sample entirely to represent sensor dropout
                    omitted_count += 1
                else:
                    # Retain reading with exact event_id, timestamp, value, and unit
                    readings.append(r)

        if omitted_count == 0:
            raise ValueError(
                f"FLT-005 sensor malfunction configuration omits zero samples: dropout interval "
                f"[{cfg.dropout_start_seconds}, {cfg.dropout_end_seconds}) contains no emitted "
                f"sample points for channel '{cfg.dropout_channel}' (duration={cfg.duration_seconds}, "
                f"interval={cfg.reporting_interval_seconds})"
            )

        return readings

    def generate_episode(self) -> ScenarioEpisode:
        """Return evaluator episode packaging scenario metadata and telemetry stream."""
        return ScenarioEpisode(
            scenario_id=self.config.scenario_id,
            scenario_name=self.config.scenario_name,
            onset_seconds=self.config.dropout_start_seconds,
            seed=self.config.seed,
            readings=self.generate(),
        )


def generate_sensor_malfunction_stream(
    start_time: str,
    duration_seconds: float,
    dropout_channel: str,
    dropout_start_seconds: float,
    dropout_end_seconds: float,
    reporting_interval_seconds: float = 1.0,
    seed: int = 42,
    source_id: str = "sensor-sim-01",
    machine_id: Optional[str] = None,
    base_rpm: float = 1750.0,
    base_temperature: float = 62.0,
    base_vibration: float = 2.4,
    base_current: float = 9.2,
) -> List[ReplayReading]:
    """Convenience helper to generate a sensor malfunction telemetry stream."""
    config = SensorMalfunctionScenarioConfig(
        start_time=start_time,
        duration_seconds=duration_seconds,
        dropout_channel=dropout_channel,
        dropout_start_seconds=dropout_start_seconds,
        dropout_end_seconds=dropout_end_seconds,
        reporting_interval_seconds=reporting_interval_seconds,
        seed=seed,
        source_id=source_id,
        machine_id=machine_id,
        base_rpm=base_rpm,
        base_temperature=base_temperature,
        base_vibration=base_vibration,
        base_current=base_current,
    )
    return SensorMalfunctionScenarioGenerator(config).generate()
