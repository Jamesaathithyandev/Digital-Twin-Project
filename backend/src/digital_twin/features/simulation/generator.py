"""Healthy motor telemetry stream generator.

CDT Stage 04 · Checkpoint 04B (Document 008 §8 & Document 032 Stage 04):
- Given an explicit start time, duration, reporting interval, and seed,
  produces an ordered stream of simulated RPM, temperature, vibration RMS,
  and current RMS readings.
- Uses existing channel units ("RPM", "°C", "m/s²", "A") and valid numeric ranges.
- Generates observation times and event IDs deterministically.
- Keeps scenario labels strictly out of the telemetry payload.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from digital_twin.features.simulation.replay import ReplayReading
from digital_twin.features.telemetry.service import validate_iso_timestamp


@dataclass(frozen=True)
class HealthyGeneratorConfig:
    """Configuration for deterministic healthy motor telemetry generation."""

    start_time: str
    duration_seconds: float
    reporting_interval_seconds: float = 1.0
    seed: int = 42
    source_id: str = "sensor-sim-01"
    machine_id: Optional[str] = None
    base_rpm: float = 1750.0
    base_temperature: float = 62.0
    base_vibration: float = 2.4
    base_current: float = 9.2

    def __post_init__(self) -> None:
        if self.duration_seconds <= 0:
            raise ValueError(
                f"duration_seconds must be positive, got {self.duration_seconds}"
            )
        if self.reporting_interval_seconds <= 0:
            raise ValueError(
                f"reporting_interval_seconds must be positive, got {self.reporting_interval_seconds}"
            )
        validate_iso_timestamp(self.start_time)


def format_observation_timestamp(dt: datetime) -> str:
    """Format UTC datetime as ISO 8601 string, preserving fractional seconds if present."""
    if dt.microsecond == 0:
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    if dt.microsecond % 1000 == 0:
        ms = dt.microsecond // 1000
        return f"{dt.strftime('%Y-%m-%dT%H:%M:%S')}.{ms:03d}Z"
    return f"{dt.strftime('%Y-%m-%dT%H:%M:%S')}.{dt.microsecond:06d}Z"


class HealthyMotorGenerator:
    """Deterministic healthy motor generator producing repeatable telemetry streams."""

    def __init__(self, config: HealthyGeneratorConfig) -> None:
        self.config = config

    def generate(self) -> List[ReplayReading]:
        """Produce an ordered stream of simulated RPM, temperature, vibration, and current readings."""
        cfg = self.config
        start_dt = validate_iso_timestamp(cfg.start_time).astimezone(timezone.utc)
        steps = max(1, int(round(cfg.duration_seconds / cfg.reporting_interval_seconds)))

        # Isolated RNG seeded strictly from configuration for repeatable variation
        rng = random.Random(cfg.seed)

        readings: List[ReplayReading] = []

        for k in range(steps):
            microsec_offset = int(round(k * cfg.reporting_interval_seconds * 1_000_000))
            obs_dt = start_dt + timedelta(microseconds=microsec_offset)
            obs_time_str = format_observation_timestamp(obs_dt)

            # Normal operational load modulation and noise
            load_factor = 0.04 * math.sin(2.0 * math.pi * k / max(1, steps))

            # 1. RPM: Nominal ~1750 RPM, subtle load response and sensor noise
            rpm_noise = rng.uniform(-3.5, 3.5)
            rpm_val = round(cfg.base_rpm * (1.0 - 0.015 * load_factor) + rpm_noise, 1)

            # 2. Temperature: Housing surface temperature (°C), smooth thermal drift and noise
            temp_drift = 1.2 * (k / max(1, steps)) + rng.uniform(-0.25, 0.25)
            temp_val = round(cfg.base_temperature + temp_drift, 1)

            # 3. Vibration: Radial single-axis acceleration RMS (m/s²), non-negative
            vib_noise = rng.uniform(-0.12, 0.12)
            vib_val = round(
                max(0.0, cfg.base_vibration * (1.0 + 0.02 * load_factor) + vib_noise), 2
            )

            # 4. Current: Motor supply RMS current (A), non-negative
            curr_noise = rng.uniform(-0.15, 0.15)
            curr_val = round(
                max(0.0, cfg.base_current * (1.0 + 0.03 * load_factor) + curr_noise), 2
            )

            # Deterministic event identifiers: evt-sim-<seed>-<step>-<channel>
            # NOTE: Scenario labels (e.g. 'healthy') are strictly excluded from the payload
            readings.append(
                ReplayReading(
                    event_id=f"evt-sim-{cfg.seed}-{k:04d}-rpm",
                    source_id=cfg.source_id,
                    channel="rpm",
                    value=rpm_val,
                    unit="RPM",
                    observed_at=obs_time_str,
                    machine_id=cfg.machine_id,
                )
            )
            readings.append(
                ReplayReading(
                    event_id=f"evt-sim-{cfg.seed}-{k:04d}-temp",
                    source_id=cfg.source_id,
                    channel="temperature",
                    value=temp_val,
                    unit="°C",
                    observed_at=obs_time_str,
                    machine_id=cfg.machine_id,
                )
            )
            readings.append(
                ReplayReading(
                    event_id=f"evt-sim-{cfg.seed}-{k:04d}-vib",
                    source_id=cfg.source_id,
                    channel="vibration",
                    value=vib_val,
                    unit="m/s²",
                    observed_at=obs_time_str,
                    machine_id=cfg.machine_id,
                )
            )
            readings.append(
                ReplayReading(
                    event_id=f"evt-sim-{cfg.seed}-{k:04d}-curr",
                    source_id=cfg.source_id,
                    channel="current",
                    value=curr_val,
                    unit="A",
                    observed_at=obs_time_str,
                    machine_id=cfg.machine_id,
                )
            )

        return readings


def generate_healthy_stream(
    start_time: str,
    duration_seconds: float,
    reporting_interval_seconds: float = 1.0,
    seed: int = 42,
    source_id: str = "sensor-sim-01",
    machine_id: Optional[str] = None,
    base_rpm: float = 1750.0,
    base_temperature: float = 62.0,
    base_vibration: float = 2.4,
    base_current: float = 9.2,
) -> List[ReplayReading]:
    """Convenience helper to generate a healthy motor telemetry stream."""
    config = HealthyGeneratorConfig(
        start_time=start_time,
        duration_seconds=duration_seconds,
        reporting_interval_seconds=reporting_interval_seconds,
        seed=seed,
        source_id=source_id,
        machine_id=machine_id,
        base_rpm=base_rpm,
        base_temperature=base_temperature,
        base_vibration=base_vibration,
        base_current=base_current,
    )
    return HealthyMotorGenerator(config).generate()
