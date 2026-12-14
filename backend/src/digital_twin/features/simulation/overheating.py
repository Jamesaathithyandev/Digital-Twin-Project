"""FLT-001 Overheating fault scenario generator.

CDT Stage 04 · Checkpoint 04C (Document 008 §8 & Document 032 Stage 04):
- Baseline is the healthy motor generator.
- Explicit onset and configurable temperature rise.
- Before onset, readings match the healthy run with the same seed 100%.
- After onset, only temperature changes so the effect can be compared at the same simulated load.
- Fault label ('FLT-001') and onset metadata are kept strictly outside telemetry payloads and event IDs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from digital_twin.features.simulation.generator import (
    HealthyGeneratorConfig,
    HealthyMotorGenerator,
)
from digital_twin.features.simulation.replay import ReplayReading
from digital_twin.features.telemetry.service import validate_iso_timestamp


@dataclass(frozen=True)
class OverheatingScenarioConfig:
    """Configuration for deterministic overheating fault scenario (FLT-001)."""

    start_time: str
    duration_seconds: float
    reporting_interval_seconds: float = 1.0
    seed: int = 42
    source_id: str = "sensor-sim-01"
    machine_id: Optional[str] = None
    onset_seconds: float = 10.0
    temperature_rise: float = 25.0
    base_rpm: float = 1750.0
    base_temperature: float = 62.0
    base_vibration: float = 2.4
    base_current: float = 9.2

    # Evaluator-only metadata (strictly kept outside telemetry payload)
    scenario_id: str = "FLT-001"
    scenario_name: str = "Overheating"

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
        if self.temperature_rise <= 0:
            raise ValueError(
                f"temperature_rise must be positive, got {self.temperature_rise}"
            )
        validate_iso_timestamp(self.start_time)


@dataclass(frozen=True)
class ScenarioEpisode:
    """Evaluator-controlled episode holding scenario metadata and telemetry stream.

    CDT Stage 04 · Checkpoint 04C (Document 008 §8 & Document 032 Stage 04):
    Fault labels ('FLT-001') and onset metadata stay in this evaluator container
    and are never placed in the telemetry payload (ReplayReading).
    """

    scenario_id: str
    scenario_name: str
    onset_seconds: float
    seed: int
    readings: List[ReplayReading]


class OverheatingScenarioGenerator:
    """Deterministic FLT-001 overheating scenario generator."""

    def __init__(self, config: OverheatingScenarioConfig) -> None:
        self.config = config

    def generate(self) -> List[ReplayReading]:
        """Produce an ordered stream of simulated readings for the overheating scenario.

        - Baseline: exact same healthy generator stream for the identical seed.
        - Before onset (elapsed <= onset_seconds): 100% identical to healthy stream.
        - After onset (elapsed > onset_seconds): only temperature rises gradually.
        - RPM, vibration, and current stay 100% identical to healthy stream.
        - Telemetry payloads and event IDs contain zero fault labels or onset metadata.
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
                if r.channel == "temperature" and elapsed > cfg.onset_seconds:
                    if post_onset_duration > 0:
                        progress = (elapsed - cfg.onset_seconds) / post_onset_duration
                    else:
                        progress = 1.0
                    rise = round(cfg.temperature_rise * progress, 1)
                    new_temp = round(r.value + rise, 1)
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
                else:
                    # RPM, vibration, current, and pre-onset temperature are identical to healthy
                    readings.append(r)

        # Reject any configuration producing no temperature reading above the paired healthy baseline
        has_temperature_rise = any(
            r.value > h.value
            for r, h in zip(readings, healthy_readings)
            if r.channel == "temperature"
        )
        if not has_temperature_rise:
            raise ValueError(
                f"FLT-001 overheating configuration produces no temperature reading above "
                f"the paired healthy baseline: onset_seconds={cfg.onset_seconds} occurs at or "
                f"after the final emitted sample (duration={cfg.duration_seconds}, "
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


def generate_overheating_stream(
    start_time: str,
    duration_seconds: float,
    reporting_interval_seconds: float = 1.0,
    seed: int = 42,
    onset_seconds: float = 10.0,
    temperature_rise: float = 25.0,
    source_id: str = "sensor-sim-01",
    machine_id: Optional[str] = None,
    base_rpm: float = 1750.0,
    base_temperature: float = 62.0,
    base_vibration: float = 2.4,
    base_current: float = 9.2,
) -> List[ReplayReading]:
    """Convenience helper to generate an overheating telemetry stream."""
    config = OverheatingScenarioConfig(
        start_time=start_time,
        duration_seconds=duration_seconds,
        reporting_interval_seconds=reporting_interval_seconds,
        seed=seed,
        source_id=source_id,
        machine_id=machine_id,
        onset_seconds=onset_seconds,
        temperature_rise=temperature_rise,
        base_rpm=base_rpm,
        base_temperature=base_temperature,
        base_vibration=base_vibration,
        base_current=base_current,
    )
    return OverheatingScenarioGenerator(config).generate()
