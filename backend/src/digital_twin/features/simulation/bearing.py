"""FLT-004 Bearing Degradation fault scenario generator.

CDT Stage 04 · Checkpoint 04F (Document 008 §8 & Document 032 Stage 04):
- Baseline is the same-seed healthy motor generator.
- All channels remain 100% identical to healthy baseline through onset.
- After onset, introduces a gradual rise in aggregate radial acceleration RMS vibration in m/s².
- Allows a configurable temperature rise (including 0.0 for vibration-only case).
- Includes a vibration-only case that overlaps the aggregate RMS vibration range of rotor
  imbalance (FLT-003) to enable diagnostic ambiguity evaluation.
- Leaves frequency and order features out of telemetry, matching the aggregate RMS sensor profile.
- Fault labels ('FLT-004') and onset metadata stay strictly outside telemetry payloads and event IDs.
- Configurations producing no observable change in emitted samples are safely rejected.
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
class BearingDegradationScenarioConfig:
    """Configuration for deterministic bearing degradation fault scenario (FLT-004)."""

    start_time: str
    duration_seconds: float
    reporting_interval_seconds: float = 1.0
    seed: int = 42
    source_id: str = "sensor-sim-01"
    machine_id: Optional[str] = None
    onset_seconds: float = 10.0
    vibration_rise: float = 4.2  # Radial acceleration RMS elevation in m/s² above healthy baseline
    temperature_rise: float = 0.0  # Optional thermal elevation in °C (0.0 for vibration-only case)
    base_rpm: float = 1750.0
    base_temperature: float = 62.0
    base_vibration: float = 2.4
    base_current: float = 9.2

    # Evaluator-only metadata (strictly kept outside telemetry payload)
    scenario_id: str = "FLT-004"
    scenario_name: str = "Bearing Degradation"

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
        if self.temperature_rise < 0:
            raise ValueError(
                f"temperature_rise must be non-negative, got {self.temperature_rise}"
            )
        validate_iso_timestamp(self.start_time)


class BearingDegradationScenarioGenerator:
    """Deterministic FLT-004 bearing degradation scenario generator."""

    def __init__(self, config: BearingDegradationScenarioConfig) -> None:
        self.config = config

    def generate(self) -> List[ReplayReading]:
        """Produce an ordered stream of simulated readings for the bearing degradation scenario.

        - Baseline: exact same healthy generator stream for the identical seed.
        - At and before onset (elapsed <= onset_seconds): 100% identical to healthy baseline.
        - After onset (elapsed > onset_seconds):
          - Radial acceleration RMS vibration in m/s² rises gradually relative to healthy baseline.
          - If temperature_rise > 0, temperature rises gradually due to frictional heating in degraded bearing.
          - RPM and current remain 100% identical to healthy baseline.
        - Telemetry payloads and event IDs contain zero fault labels or onset metadata.
        - Rejects configurations producing no observable change in emitted samples.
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
                        # Gradual rise in aggregate vibration RMS as raceway / rolling element flaking progresses
                        vib_addition = round(cfg.vibration_rise * progress, 2)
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
                    elif r.channel == "temperature" and cfg.temperature_rise > 0:
                        # Gradual thermal rise from bearing contact friction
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
                    else:
                        # RPM, current, and temperature (when temperature_rise == 0) remain identical to healthy baseline
                        readings.append(r)
                else:
                    # At and before onset, all channels are 100% identical to baseline
                    readings.append(r)

        # Reject configurations that produce no observable change in emitted samples
        has_vibration_rise = any(
            r.value > h.value
            for r, h in zip(readings, healthy_readings)
            if r.channel == "vibration"
        )
        if cfg.temperature_rise > 0:
            has_temperature_rise = any(
                r.value > h.value
                for r, h in zip(readings, healthy_readings)
                if r.channel == "temperature"
            )
        else:
            has_temperature_rise = True

        if not (has_vibration_rise and has_temperature_rise):
            raise ValueError(
                f"FLT-004 bearing degradation configuration produces no observable change "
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


def generate_bearing_degradation_stream(
    start_time: str,
    duration_seconds: float,
    reporting_interval_seconds: float = 1.0,
    seed: int = 42,
    onset_seconds: float = 10.0,
    vibration_rise: float = 4.2,
    temperature_rise: float = 0.0,
    source_id: str = "sensor-sim-01",
    machine_id: Optional[str] = None,
    base_rpm: float = 1750.0,
    base_temperature: float = 62.0,
    base_vibration: float = 2.4,
    base_current: float = 9.2,
) -> List[ReplayReading]:
    """Convenience helper to generate a bearing degradation telemetry stream."""
    config = BearingDegradationScenarioConfig(
        start_time=start_time,
        duration_seconds=duration_seconds,
        reporting_interval_seconds=reporting_interval_seconds,
        seed=seed,
        source_id=source_id,
        machine_id=machine_id,
        onset_seconds=onset_seconds,
        vibration_rise=vibration_rise,
        temperature_rise=temperature_rise,
        base_rpm=base_rpm,
        base_temperature=base_temperature,
        base_vibration=base_vibration,
        base_current=base_current,
    )
    return BearingDegradationScenarioGenerator(config).generate()
