"""FLT-006 Motor Stall fault scenario generator.

CDT Stage 04 · Checkpoint 04H (Document 008 §8 & Document 032 Stage 04):
- Baseline is the same-seed healthy stream.
- All readings remain 100% identical to healthy baseline through the configured onset.
- After onset, simulates a speed drop to zero RPM alongside elevated locked-rotor current.
- Emits zero RPM as a valid numeric reading so stall remains distinct from sensor dropout.
- Compares each emitted post-onset current reading, after rounding, with its same-time healthy baseline.
- Rejects configurations where a zero-RPM stall sample would have equal or lower current than its paired baseline.
- Current values are synthetic scenario settings configured for repeatable simulation and evaluation.
- Temperature and vibration remain completely unchanged for this scenario.
- Fault labels ('FLT-006') and onset metadata stay strictly outside telemetry payloads and event IDs.
- Configurations producing no stall sample in emitted stream are safely rejected with ValueError.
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
class MotorStallScenarioConfig:
    """Configuration for deterministic motor stall scenario (FLT-006).

    Note: Current values and stall_current settings are synthetic scenario parameters
    designed for repeatable simulation and evaluation.
    """

    start_time: str
    duration_seconds: float
    reporting_interval_seconds: float = 1.0
    seed: int = 42
    source_id: str = "sensor-sim-01"
    machine_id: Optional[str] = None
    onset_seconds: float = 10.0
    stall_current: float = 48.0  # Synthetic abnormal locked-rotor current in Amperes
    base_rpm: float = 1750.0
    base_temperature: float = 62.0
    base_vibration: float = 2.4
    base_current: float = 9.2

    # Evaluator-only metadata (strictly kept outside telemetry payload)
    scenario_id: str = "FLT-006"
    scenario_name: str = "Motor Stall"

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
        if self.stall_current <= 0:
            raise ValueError(
                f"stall_current must be positive, got {self.stall_current}"
            )
        validate_iso_timestamp(self.start_time)


class MotorStallScenarioGenerator:
    """Deterministic FLT-006 motor stall scenario generator."""

    def __init__(self, config: MotorStallScenarioConfig) -> None:
        self.config = config

    def generate(self) -> List[ReplayReading]:
        """Produce an ordered stream of simulated readings for the motor stall scenario.

        - Baseline: exact same healthy generator stream for the identical seed.
        - At and before onset (elapsed <= onset_seconds): 100% identical to healthy baseline.
        - After onset (elapsed > onset_seconds):
          - Speed drops to zero RPM (emitted as a valid 0.0 reading with unit 'RPM').
          - Supply current elevates to locked-rotor stall current.
          - Temperature and vibration remain 100% identical to healthy baseline.
        - Telemetry payloads and event IDs contain zero fault labels or onset metadata.
        - Rejects configurations producing no stall sample in the emitted stream.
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
        stall_count = 0

        for step in range(steps):
            elapsed = step * cfg.reporting_interval_seconds
            step_readings = healthy_readings[step * 4 : (step + 1) * 4]

            for r in step_readings:
                if elapsed > cfg.onset_seconds:
                    if r.channel == "rpm":
                        # Locked-rotor stationary condition: speed is zero RPM
                        # Emitted as valid 0.0 reading, distinct from sensor dropout
                        stall_count += 1
                        readings.append(
                            ReplayReading(
                                event_id=r.event_id,
                                source_id=r.source_id,
                                channel=r.channel,
                                value=0.0,
                                unit=r.unit,
                                observed_at=r.observed_at,
                                machine_id=r.machine_id,
                            )
                        )
                    elif r.channel == "current":
                        # Stator locked-rotor inrush / stall current (synthetic scenario setting)
                        new_curr = round(cfg.stall_current, 2)
                        # Compare emitted post-onset current reading with its same-time healthy baseline
                        if new_curr <= r.value:
                            raise ValueError(
                                f"FLT-006 motor stall configuration produces post-onset current ({new_curr} A) "
                                f"equal to or lower than its paired healthy baseline ({r.value} A) at {r.observed_at}: "
                                f"stall_current={cfg.stall_current} is not elevated above baseline "
                                f"(current values are synthetic scenario settings)"
                            )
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
                    else:
                        # Temperature and vibration remain unchanged for this checkpoint
                        readings.append(r)
                else:
                    # At and before onset, all channels are 100% identical to baseline
                    readings.append(r)

        if stall_count == 0:
            raise ValueError(
                f"FLT-006 motor stall configuration produces no stall sample: "
                f"onset_seconds={cfg.onset_seconds} occurs at or after the final emitted sample "
                f"(duration={cfg.duration_seconds}, interval={cfg.reporting_interval_seconds})"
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


def generate_motor_stall_stream(
    start_time: str,
    duration_seconds: float,
    reporting_interval_seconds: float = 1.0,
    seed: int = 42,
    onset_seconds: float = 10.0,
    stall_current: float = 48.0,
    source_id: str = "sensor-sim-01",
    machine_id: Optional[str] = None,
    base_rpm: float = 1750.0,
    base_temperature: float = 62.0,
    base_vibration: float = 2.4,
    base_current: float = 9.2,
) -> List[ReplayReading]:
    """Convenience helper to generate a motor stall telemetry stream."""
    config = MotorStallScenarioConfig(
        start_time=start_time,
        duration_seconds=duration_seconds,
        reporting_interval_seconds=reporting_interval_seconds,
        seed=seed,
        source_id=source_id,
        machine_id=machine_id,
        onset_seconds=onset_seconds,
        stall_current=stall_current,
        base_rpm=base_rpm,
        base_temperature=base_temperature,
        base_vibration=base_vibration,
        base_current=base_current,
    )
    return MotorStallScenarioGenerator(config).generate()
