"""FLT-002 Mechanical Overload fault scenario generator.

CDT Stage 04 · Checkpoint 04D (Document 008 §8 & Document 032 Stage 04):
- Baseline is the same-seed healthy generator.
- Configurable overload onset that increases current and temperature, with optional RPM reduction.
- Readings at and before onset remain 100% identical to the healthy baseline.
- Vibration remains completely unchanged for this scenario.
- Fault labels ('FLT-002') and onset metadata are kept strictly outside telemetry payloads and event IDs.
- Configurations producing no measurable overload in emitted samples are safely rejected.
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


@dataclass(frozen=True)
class MechanicalOverloadScenarioConfig:
    """Configuration for deterministic mechanical overload fault scenario (FLT-002)."""

    start_time: str
    duration_seconds: float
    reporting_interval_seconds: float = 1.0
    seed: int = 42
    source_id: str = "sensor-sim-01"
    machine_id: Optional[str] = None
    onset_seconds: float = 10.0
    current_rise: float = 4.5  # Amperes above healthy baseline
    temperature_rise: float = 18.0  # Degrees Celsius rise from sustained overload thermal losses
    rpm_drop: float = 85.0  # Optional reduction in RPM due to increased motor slip under heavy torque
    base_rpm: float = 1750.0
    base_temperature: float = 62.0
    base_vibration: float = 2.4
    base_current: float = 9.2

    # Evaluator-only metadata (strictly kept outside telemetry payload)
    scenario_id: str = "FLT-002"
    scenario_name: str = "Mechanical Overload"

    def __post_init__(self) -> None:
        if self.duration_seconds <= 0:
            raise ValueError(
                f"duration_seconds must be positive, got {self.duration_seconds}"
            )
        if self.reporting_interval_seconds <= 0:
            raise ValueError(
                f"reporting_interval_seconds must be positive, got {self.reporting_interval_seconds}"
            )
        if self.onset_seconds < 0:
            raise ValueError(
                f"onset_seconds must be non-negative, got {self.onset_seconds}"
            )
        if self.onset_seconds > self.duration_seconds:
            raise ValueError(
                f"onset_seconds ({self.onset_seconds}) cannot exceed duration_seconds ({self.duration_seconds})"
            )
        if self.current_rise <= 0:
            raise ValueError(
                f"current_rise must be positive, got {self.current_rise}"
            )
        if self.temperature_rise <= 0:
            raise ValueError(
                f"temperature_rise must be positive, got {self.temperature_rise}"
            )
        if self.rpm_drop < 0:
            raise ValueError(
                f"rpm_drop must be non-negative, got {self.rpm_drop}"
            )
        validate_iso_timestamp(self.start_time)


class MechanicalOverloadScenarioGenerator:
    """Deterministic FLT-002 mechanical overload scenario generator."""

    def __init__(self, config: MechanicalOverloadScenarioConfig) -> None:
        self.config = config

    def generate(self) -> List[ReplayReading]:
        """Produce an ordered stream of simulated readings for the mechanical overload scenario.

        - Baseline: exact same healthy generator stream for the identical seed.
        - At and before onset (elapsed <= onset_seconds): 100% identical to healthy baseline.
        - After onset (elapsed > onset_seconds):
          - Current increases to overcome mechanical torque overload.
          - Temperature rises gradually due to thermal buildup.
          - RPM optionally drops if rpm_drop > 0.
          - Vibration remains 100% identical to healthy baseline.
        - Telemetry payloads and event IDs contain zero fault labels or onset metadata.
        - Rejects configurations producing no measurable overload in emitted samples.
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
        post_onset_duration = cfg.duration_seconds - cfg.onset_seconds

        readings: List[ReplayReading] = []
        steps = len(healthy_readings) // 4

        for step in range(steps):
            elapsed = step * cfg.reporting_interval_seconds
            step_readings = healthy_readings[step * 4 : (step + 1) * 4]

            for r in step_readings:
                if elapsed > cfg.onset_seconds:
                    progress = (
                        (elapsed - cfg.onset_seconds) / post_onset_duration
                        if post_onset_duration > 0
                        else 1.0
                    )

                    if r.channel == "current":
                        # Motor current steps up immediately under mechanical load, with slight progression
                        curr_addition = round(cfg.current_rise * (0.80 + 0.20 * progress), 2)
                        new_curr = round(r.value + curr_addition, 2)
                        readings.append(
                            ReplayReading(
                                event_id=r.event_id,
                                source_id=r.source_id,
                                channel=r.channel,
                                value=new_curr,
                                unit=r.unit,
                                observed_at=r.observed_at,
                                machine_id=r.machine_id,
                            )
                        )
                    elif r.channel == "temperature":
                        # Thermal buildup rises gradually over time
                        temp_addition = round(cfg.temperature_rise * progress, 1)
                        new_temp = round(r.value + temp_addition, 1)
                        readings.append(
                            ReplayReading(
                                event_id=r.event_id,
                                source_id=r.source_id,
                                channel=r.channel,
                                value=new_temp,
                                unit=r.unit,
                                observed_at=r.observed_at,
                                machine_id=r.machine_id,
                            )
                        )
                    elif r.channel == "rpm" and cfg.rpm_drop > 0:
                        # Optional motor slip reduction under heavy torque
                        rpm_reduction = round(cfg.rpm_drop * (0.75 + 0.25 * progress), 1)
                        new_rpm = round(max(0.0, r.value - rpm_reduction), 1)
                        readings.append(
                            ReplayReading(
                                event_id=r.event_id,
                                source_id=r.source_id,
                                channel=r.channel,
                                value=new_rpm,
                                unit=r.unit,
                                observed_at=r.observed_at,
                                machine_id=r.machine_id,
                            )
                        )
                    else:
                        # Vibration remains unchanged; RPM remains unchanged if rpm_drop == 0
                        readings.append(r)
                else:
                    # At and before onset, all channels are 100% identical to baseline
                    readings.append(r)

        # Reject configurations that produce no measurable overload in emitted samples
        has_current_rise = any(
            r.value > h.value
            for r, h in zip(readings, healthy_readings)
            if r.channel == "current"
        )
        has_temp_rise = any(
            r.value > h.value
            for r, h in zip(readings, healthy_readings)
            if r.channel == "temperature"
        )
        if not (has_current_rise and has_temp_rise):
            raise ValueError(
                f"FLT-002 mechanical overload configuration produces no measurable overload "
                f"in emitted samples: onset_seconds={cfg.onset_seconds} occurs at or after "
                f"the final emitted sample (duration={cfg.duration_seconds}, "
                f"interval={cfg.reporting_interval_seconds})"
            )

        return readings

    def generate_episode(self) -> ScenarioEpisode:
        """Return evaluator episode packaging scenario metadata and telemetry stream."""
        return ScenarioEpisode(
            scenario_id=self.config.scenario_id,
            scenario_name=self.config.scenario_name,
            onset_seconds=self.config.onset_seconds,
            seed=self.config.seed,
            readings=self.generate(),
        )


def generate_mechanical_overload_stream(
    start_time: str,
    duration_seconds: float,
    reporting_interval_seconds: float = 1.0,
    seed: int = 42,
    onset_seconds: float = 10.0,
    current_rise: float = 4.5,
    temperature_rise: float = 18.0,
    rpm_drop: float = 85.0,
    source_id: str = "sensor-sim-01",
    machine_id: Optional[str] = None,
    base_rpm: float = 1750.0,
    base_temperature: float = 62.0,
    base_vibration: float = 2.4,
    base_current: float = 9.2,
) -> List[ReplayReading]:
    """Convenience helper to generate a mechanical overload telemetry stream."""
    config = MechanicalOverloadScenarioConfig(
        start_time=start_time,
        duration_seconds=duration_seconds,
        reporting_interval_seconds=reporting_interval_seconds,
        seed=seed,
        source_id=source_id,
        machine_id=machine_id,
        onset_seconds=onset_seconds,
        current_rise=current_rise,
        temperature_rise=temperature_rise,
        rpm_drop=rpm_drop,
        base_rpm=base_rpm,
        base_temperature=base_temperature,
        base_vibration=base_vibration,
        base_current=base_current,
    )
    return MechanicalOverloadScenarioGenerator(config).generate()
