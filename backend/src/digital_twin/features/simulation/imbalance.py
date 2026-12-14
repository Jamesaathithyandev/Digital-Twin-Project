"""FLT-003 Rotor Imbalance fault scenario generator.

CDT Stage 04 · Checkpoint 04E (Document 008 §8 & Document 032 Stage 04):
- Baseline is the same-seed healthy motor generator.
- Configurable onset that elevates radial acceleration RMS vibration in m/s².
- Readings at and before onset remain 100% identical to the healthy baseline.
- RPM, temperature, and current remain completely unchanged for this scenario.
- The current profile exposes aggregate RMS, so frequency and order features
  are left out of the generated telemetry.
- Fault labels ('FLT-003') and onset metadata are kept strictly outside telemetry
  payloads and event IDs, packaging them in evaluator-controlled ScenarioEpisode.
- Configurations producing no measurable vibration rise in emitted samples are safely rejected.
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
class RotorImbalanceScenarioConfig:
    """Configuration for deterministic rotor imbalance fault scenario (FLT-003)."""

    start_time: str
    duration_seconds: float
    reporting_interval_seconds: float = 1.0
    seed: int = 42
    source_id: str = "sensor-sim-01"
    machine_id: Optional[str] = None
    onset_seconds: float = 10.0
    vibration_rise: float = 4.2  # Radial acceleration RMS elevation in m/s² above healthy baseline
    base_rpm: float = 1750.0
    base_temperature: float = 62.0
    base_vibration: float = 2.4
    base_current: float = 9.2

    # Evaluator-only metadata (strictly kept outside telemetry payload)
    scenario_id: str = "FLT-003"
    scenario_name: str = "Rotor Imbalance"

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
        if self.vibration_rise <= 0:
            raise ValueError(
                f"vibration_rise must be positive, got {self.vibration_rise}"
            )
        validate_iso_timestamp(self.start_time)


class RotorImbalanceScenarioGenerator:
    """Deterministic FLT-003 rotor imbalance scenario generator."""

    def __init__(self, config: RotorImbalanceScenarioConfig) -> None:
        self.config = config

    def generate(self) -> List[ReplayReading]:
        """Produce an ordered stream of simulated readings for the rotor imbalance scenario.

        - Baseline: exact same healthy generator stream for the identical seed.
        - At and before onset (elapsed <= onset_seconds): 100% identical to healthy baseline.
        - After onset (elapsed > onset_seconds):
          - Radial acceleration RMS vibration in m/s² rises measurably above healthy baseline.
          - RPM, temperature, and current remain 100% identical to healthy baseline.
        - The current profile exposes aggregate RMS, so frequency and order features
          remain strictly excluded from generated telemetry.
        - Telemetry payloads and event IDs contain zero fault labels or onset metadata.
        - Rejects configurations producing no measurable vibration rise in emitted samples.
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

                    if r.channel == "vibration":
                        # Radial acceleration RMS elevation due to unbalance centrifugal force.
                        # Unbalance force is present immediately at 1X RPM once onset occurs,
                        # stepping up measurably and progressing to full configured elevation.
                        vib_addition = round(cfg.vibration_rise * (0.80 + 0.20 * progress), 2)
                        new_vib = round(r.value + vib_addition, 2)
                        readings.append(
                            ReplayReading(
                                event_id=r.event_id,
                                source_id=r.source_id,
                                channel=r.channel,
                                value=new_vib,
                                unit=r.unit,
                                observed_at=r.observed_at,
                                machine_id=r.machine_id,
                            )
                        )
                    else:
                        # RPM, temperature, and current remain 100% identical to healthy baseline
                        readings.append(r)
                else:
                    # At and before onset, all channels are 100% identical to baseline
                    readings.append(r)

        # Reject configurations that produce no measurable vibration rise in emitted samples
        has_vibration_rise = any(
            r.value > h.value
            for r, h in zip(readings, healthy_readings)
            if r.channel == "vibration"
        )
        if not has_vibration_rise:
            raise ValueError(
                f"FLT-003 rotor imbalance configuration produces no measurable vibration rise "
                f"above the paired healthy baseline in emitted samples: onset_seconds={cfg.onset_seconds} "
                f"occurs at or after the final emitted sample (duration={cfg.duration_seconds}, "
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


def generate_rotor_imbalance_stream(
    start_time: str,
    duration_seconds: float,
    reporting_interval_seconds: float = 1.0,
    seed: int = 42,
    onset_seconds: float = 10.0,
    vibration_rise: float = 4.2,
    source_id: str = "sensor-sim-01",
    machine_id: Optional[str] = None,
    base_rpm: float = 1750.0,
    base_temperature: float = 62.0,
    base_vibration: float = 2.4,
    base_current: float = 9.2,
) -> List[ReplayReading]:
    """Convenience helper to generate a rotor imbalance telemetry stream."""
    config = RotorImbalanceScenarioConfig(
        start_time=start_time,
        duration_seconds=duration_seconds,
        reporting_interval_seconds=reporting_interval_seconds,
        seed=seed,
        source_id=source_id,
        machine_id=machine_id,
        onset_seconds=onset_seconds,
        vibration_rise=vibration_rise,
        base_rpm=base_rpm,
        base_temperature=base_temperature,
        base_vibration=base_vibration,
        base_current=base_current,
    )
    return RotorImbalanceScenarioGenerator(config).generate()
