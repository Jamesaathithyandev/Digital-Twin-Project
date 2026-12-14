"""Telemetry ingestion service and validation.

CDT Checkpoints 01C, 01D, 02F, 03A, 03B, & 03C.
Uses test-only in-memory storage.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from digital_twin.features.assets.service import AssetService


DOCUMENTED_RPM_UNITS = frozenset({"rpm", "rev/min", "revolutions per minute", "r/min"})
DOCUMENTED_TEMPERATURE_UNITS = frozenset(
    {"°c", "c", "celsius", "degc", "deg c", "degree celsius", "degrees celsius"}
)
DOCUMENTED_VIBRATION_UNITS = frozenset(
    {
        "m/s²",
        "m/s^2",
        "m/s2",
        "m/(s^2)",
        "m / s^2",
        "m / s²",
        "m/s**2",
        "meters per second squared",
        "metre per second squared",
        "metres per second squared",
        "meter per second squared",
        "m/sec^2",
        "m/sec²",
    }
)
DOCUMENTED_CURRENT_UNITS = frozenset({"a", "amp", "amps", "ampere", "amperes"})
DOCUMENTED_PRESSURE_UNITS = frozenset(
    {"bar", "bars", "kpa", "kilopascal", "kilopascals", "pa", "pascal", "pascals", "psi", "mpa"}
)
VALID_TELEMETRY_QUALITIES = frozenset({"valid", "missing", "clipped", "sensor_fault"})


@dataclass(frozen=True)
class ChannelProfile:
    """Versioned profile for a registered telemetry channel per Document 008 §§2–3.

    CDT Stage 03 · Checkpoints 03C & 03F:
    Includes canonical unit, accepted unit aliases, expected reporting interval,
    optional plausibility bounds, measurement quantity, and optional measurement point.
    """

    channel_key: str
    version: str
    canonical_unit: str
    accepted_unit_aliases: Tuple[str, ...] = (
        "RPM",
        "rpm",
        "rev/min",
        "revolutions per minute",
        "r/min",
    )
    expected_reporting_interval_seconds: float = 1.0
    plausibility_bounds: Optional[Tuple[float, float]] = None
    measurement_quantity: str = "rotational_speed"
    measurement_point: Optional[str] = None
    axis: Optional[str] = None
    aggregation_window_seconds: Optional[float] = None

    @property
    def upper_bound(self) -> Optional[float]:
        """Convenience property for upper plausibility bound if configured."""
        if self.plausibility_bounds is not None and len(self.plausibility_bounds) >= 2:
            return self.plausibility_bounds[1]
        return None

    @property
    def accepted_units(self) -> Tuple[str, ...]:
        """Convenience property for accepted unit aliases."""
        return self.accepted_unit_aliases

    @property
    def expected_interval_seconds(self) -> float:
        """Convenience property for expected reporting interval."""
        return self.expected_reporting_interval_seconds

    def is_unit_accepted(self, unit: str) -> bool:
        """Check if unit matches canonical unit or accepted unit aliases."""
        if not isinstance(unit, str) or not unit.strip():
            return False
        norm = unit.strip().lower()
        if norm == self.canonical_unit.strip().lower():
            return True
        return any(norm == alias.strip().lower() for alias in self.accepted_unit_aliases)

    def is_value_plausible(self, value: float) -> bool:
        """Check if numeric value is within plausibility bounds if configured."""
        if self.plausibility_bounds is None:
            return True
        min_val, max_val = self.plausibility_bounds
        return min_val <= value <= max_val


DEFAULT_SIMULATED_RPM_PROFILE = ChannelProfile(
    channel_key="rpm",
    version="1.0.0",
    canonical_unit="RPM",
    accepted_unit_aliases=("RPM", "rpm", "rev/min", "revolutions per minute", "r/min"),
    expected_reporting_interval_seconds=1.0,
    plausibility_bounds=None,
    measurement_quantity="rotational_speed",
    measurement_point="rotor",
)

DEFAULT_SIMULATED_TEMPERATURE_PROFILE = ChannelProfile(
    channel_key="temperature",
    version="1.0.0",
    canonical_unit="°C",
    accepted_unit_aliases=(
        "°C",
        "degC",
        "deg C",
        "C",
        "c",
        "Celsius",
        "celsius",
        "degree Celsius",
        "degrees Celsius",
    ),
    expected_reporting_interval_seconds=1.0,
    plausibility_bounds=None,
    measurement_quantity="temperature",
    measurement_point="motor_housing",
)

DEFAULT_SIMULATED_VIBRATION_PROFILE = ChannelProfile(
    channel_key="vibration",
    version="1.0.0",
    canonical_unit="m/s²",
    accepted_unit_aliases=(
        "m/s²",
        "m/s^2",
        "m/s2",
        "m/(s^2)",
        "m / s^2",
        "m / s²",
        "m/s**2",
        "meters per second squared",
        "metre per second squared",
        "metres per second squared",
        "meter per second squared",
        "m/sec^2",
        "m/sec²",
    ),
    expected_reporting_interval_seconds=1.0,
    plausibility_bounds=None,
    measurement_quantity="acceleration_rms",
    measurement_point="motor_housing",
    axis="radial",
    aggregation_window_seconds=1.0,
)

DEFAULT_SIMULATED_CURRENT_PROFILE = ChannelProfile(
    channel_key="current",
    version="1.0.0",
    canonical_unit="A",
    accepted_unit_aliases=(
        "A",
        "a",
        "amp",
        "amps",
        "ampere",
        "amperes",
    ),
    expected_reporting_interval_seconds=1.0,
    plausibility_bounds=None,
    measurement_quantity="current_rms",
    measurement_point="motor_supply",
    aggregation_window_seconds=1.0,
)

DEFAULT_SIMULATED_PRESSURE_PROFILE = ChannelProfile(
    channel_key="pressure",
    version="1.0.0",
    canonical_unit="bar",
    accepted_unit_aliases=("bar", "bars", "kPa", "kpa", "kilopascal", "Pa", "pa", "psi", "MPa"),
    expected_reporting_interval_seconds=1.0,
    plausibility_bounds=None,
    measurement_quantity="pressure",
    measurement_point="discharge_manifold",
)


def validate_iso_timestamp(ts: str) -> datetime:
    """Validate ISO 8601 timestamp string and require an explicit time zone.

    Returns parsed timezone-aware datetime.
    Raises ValueError if malformed, empty, or missing an explicit time zone.
    """
    if not isinstance(ts, str) or not ts.strip():
        raise ValueError("Invalid observed_at timestamp: non-empty string required")

    cleaned = ts.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Malformed observed_at timestamp '{ts}': {exc}") from exc

    if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
        raise ValueError(
            f"Invalid observed_at timestamp '{ts}': explicit time zone is required"
        )

    return dt


def validate_finite_number(value: Any, channel_name: str = "telemetry") -> float:
    """Validate that the value is a finite number.

    Rejects booleans (True/False), missing (None) or non-numeric values, NaN, and infinity.
    """
    if isinstance(value, bool) or value is None or not isinstance(value, (int, float)):
        raise ValueError(
            f"Invalid {channel_name} value: finite numeric value required, got {type(value).__name__} ({value!r})"
        )

    if not math.isfinite(value):
        raise ValueError(f"Invalid {channel_name} value: non-finite numeric value ({value!r})")

    return float(value)


def validate_rpm_reading(value: Any, unit: Any) -> float:
    """Validate that the RPM value is a finite number and the unit is compatible.

    CDT Stage 03 · Checkpoint 03B:
    - Accepts finite numeric values (int, float), including valid zero RPM.
    - Rejects booleans (True/False).
    - Rejects missing (None) or non-numeric values.
    - Rejects NaN and positive/negative infinity.
    - Rejects missing or incompatible units (accepts documented RPM units: rpm, rev/min, revolutions per minute, r/min).
    - Leaves hardware-specific operating limits for the channel profile.
    """
    val = validate_finite_number(value, "RPM")

    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("Invalid RPM unit: non-empty string required")

    norm_unit = unit.strip().lower()
    if norm_unit not in DOCUMENTED_RPM_UNITS:
        raise ValueError(
            f"Incompatible unit '{unit}' for RPM channel. Documented RPM units are: {sorted(DOCUMENTED_RPM_UNITS)}"
        )

    return val


def validate_temperature_reading(value: Any, unit: Any) -> float:
    """Validate that the temperature value is a finite number and the unit is compatible.

    CDT Stage 03 · Checkpoint 03F (Document 006 FR-03 & Document 008 §3):
    - Accepts finite numeric values (int, float), including valid zero or negative Celsius.
    - Rejects booleans (True/False).
    - Rejects missing (None) or non-numeric values.
    - Rejects NaN and positive/negative infinity.
    - Rejects missing or incompatible units (accepts documented Celsius units: °C, degC, Celsius, degrees Celsius, etc.).
    - Leaves hardware-specific operating limits for the channel profile.
    """
    val = validate_finite_number(value, "temperature")

    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("Invalid temperature unit: non-empty string required")

    norm_unit = unit.strip().lower()
    if norm_unit not in DOCUMENTED_TEMPERATURE_UNITS:
        raise ValueError(
            f"Incompatible unit '{unit}' for temperature channel. Accepted degrees Celsius units: {sorted(DOCUMENTED_TEMPERATURE_UNITS)}"
        )

    return val


def validate_vibration_reading(value: Any, unit: Any) -> float:
    """Validate that the vibration RMS acceleration value is a finite non-negative number and unit is compatible.

    CDT Stage 03 · Checkpoint 03G (Document 006 FR-03 & Document 008 §3):
    - Accepts finite numeric values (int, float) >= 0.0, including valid zero vibration (0.0 m/s²).
    - Rejects negative values because RMS is nonnegative.
    - Rejects booleans (True/False).
    - Rejects missing (None) or non-numeric values.
    - Rejects NaN and positive/negative infinity.
    - Rejects missing or incompatible units (accepts documented m/s² units).
    - Leaves hardware-specific upper bounds configurable in channel profile.
    """
    val = validate_finite_number(value, "vibration")
    if val < 0.0:
        raise ValueError(
            f"Invalid vibration value: RMS acceleration must be non-negative, got {value!r}"
        )

    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("Invalid vibration unit: non-empty string required")

    norm_unit = unit.strip().lower()
    if norm_unit not in DOCUMENTED_VIBRATION_UNITS:
        raise ValueError(
            f"Incompatible unit '{unit}' for vibration channel. Accepted m/s² units: {sorted(DOCUMENTED_VIBRATION_UNITS)}"
        )

    return val


def validate_current_reading(value: Any, unit: Any) -> float:
    """Validate that the current RMS value is a finite non-negative number and unit is compatible.

    CDT Stage 03 · Checkpoint 03H (Document 006 FR-03 & Document 008 §3):
    - Accepts finite numeric values (int, float) >= 0.0, including valid zero current (0.0 A).
    - Rejects negative values because RMS is nonnegative.
    - Rejects booleans (True/False).
    - Rejects missing (None) or non-numeric values.
    - Rejects NaN and positive/negative infinity.
    - Rejects missing or incompatible units (accepts documented ampere units: A, amp, ampere, etc.).
    - Leaves hardware-specific upper bounds configurable in channel profile.
    """
    val = validate_finite_number(value, "current")
    if val < 0.0:
        raise ValueError(
            f"Invalid current value: RMS current must be non-negative, got {value!r}"
        )

    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("Invalid current unit: non-empty string required")

    norm_unit = unit.strip().lower()
    if norm_unit not in DOCUMENTED_CURRENT_UNITS:
        raise ValueError(
            f"Incompatible unit '{unit}' for current channel. Accepted ampere units: {sorted(DOCUMENTED_CURRENT_UNITS)}"
        )

    return val


def validate_pressure_reading(value: Any, unit: Any) -> float:
    """Validate that pressure is a finite non-negative number with a documented pressure unit."""
    val = validate_finite_number(value, "pressure")
    if val < 0.0:
        raise ValueError(
            f"Invalid pressure value: gauge/line pressure must be non-negative, got {value!r}"
        )

    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("Invalid pressure unit: non-empty string required")

    norm_unit = unit.strip().lower()
    if norm_unit not in DOCUMENTED_PRESSURE_UNITS:
        raise ValueError(
            f"Incompatible unit '{unit}' for pressure channel. Accepted units: {sorted(DOCUMENTED_PRESSURE_UNITS)}"
        )

    return val


@dataclass(frozen=True)
class Observation:
    """Validated telemetry observation."""

    event_id: str
    source_id: str
    machine_id: str
    channel: str
    value: float
    unit: str
    observed_at: str
    received_at: str
    provenance: str  # "simulated" or "physical"
    run_scope: str = "live"
    profile_version: Optional[str] = "1.0.0"
    quality: str = "valid"


@dataclass(frozen=True)
class TelemetryQualityIssue:
    """Recorded quality flag rejection (missing, clipped, sensor_fault) kept separate from valid twin state."""

    issue_id: str
    source_id: str
    machine_id: str
    channel: str
    quality: str
    raw_value: Optional[float]
    unit: str
    observed_at: str
    recorded_at: str
    reason: str
    run_scope: str = "live"


class QualityRejectedError(ValueError):
    """Raised when an incoming telemetry payload carries a non-valid quality flag."""

    def __init__(self, message: str, issue: Optional[TelemetryQualityIssue] = None) -> None:
        super().__init__(message)
        self.issue = issue


class TestOnlyInMemoryTelemetryRepository:
    """Test-only in-memory storage for telemetry observations and channel profiles.

    WARNING: Non-persistent storage for test and checkpoint verification only.
    """

    def __init__(self) -> None:
        self.observations: List[Observation] = []
        # Deduplication index by (source_id, run_scope, event_id)
        self.by_key: Dict[Tuple[str, str, str], Observation] = {}
        self.quality_issues: List[TelemetryQualityIssue] = []
        self.channel_profiles: Dict[str, ChannelProfile] = {}
        self.machine_channel_profiles: Dict[Tuple[str, str], ChannelProfile] = {}
        self.versioned_profiles: Dict[Tuple[Optional[str], str, str], ChannelProfile] = {}
        self.machine_overrides: Set[Tuple[str, str, str]] = set()

    def get_by_key(
        self, source_id: str, run_scope: str, event_id: str
    ) -> Optional[Observation]:
        return self.by_key.get((source_id, run_scope, event_id))

    def add_observation(self, obs: Observation) -> None:
        self.observations.append(obs)
        self.by_key[(obs.source_id, obs.run_scope, obs.event_id)] = obs

    def add_quality_issue(self, issue: TelemetryQualityIssue) -> None:
        self.quality_issues.append(issue)

    def list_quality_issues(
        self,
        machine_id: str,
        *,
        run_scope: str = "live",
        limit: int = 20,
    ) -> List[TelemetryQualityIssue]:
        scope = run_scope or "live"
        matches = [
            q for q in self.quality_issues if q.machine_id == machine_id and q.run_scope == scope
        ]
        matches.sort(key=lambda q: q.recorded_at, reverse=True)
        return matches[: max(1, limit)]

    def list_observations(self) -> List[Observation]:
        return list(self.observations)

    def list_machine_observations(
        self,
        machine_id: str,
        *,
        run_scope: str = "live",
        channel: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Observation]:
        norm_channel = channel.lower() if channel else None
        scope = run_scope or "live"
        matches = [
            obs
            for obs in self.observations
            if obs.machine_id == machine_id
            and (obs.run_scope or "live") == scope
            and (norm_channel is None or obs.channel.lower() == norm_channel)
        ]
        matches.sort(
            key=lambda obs: (
                validate_iso_timestamp(obs.observed_at),
                obs.received_at,
                obs.event_id,
            )
        )
        if limit is not None and limit > 0 and len(matches) > limit:
            return matches[-limit:]
        return matches

    def has_used_observations(self, machine_id: str, channel_key: str, version: str) -> bool:
        norm_key = channel_key.lower()
        req_version = version.strip()
        return any(
            obs.machine_id == machine_id
            and obs.channel.lower() == norm_key
            and (obs.profile_version or "1.0.0").strip() == req_version
            for obs in self.observations
        )

    def get_affected_machines_for_profile(self, channel_key: str, version: str) -> Set[str]:
        norm_key = channel_key.lower()
        req_version = version.strip()
        return {
            obs.machine_id
            for obs in self.observations
            if obs.channel.lower() == norm_key
            and (obs.profile_version or "1.0.0").strip() == req_version
        }

    def has_machine_override(self, machine_id: str, channel_key: str, version: str) -> bool:
        norm_key = channel_key.lower()
        v = version.strip()
        if (machine_id, norm_key, v) in self.machine_overrides:
            return True
        if (machine_id, norm_key, v) in self.versioned_profiles:
            return True
        if (machine_id, norm_key) in self.machine_channel_profiles:
            if self.machine_channel_profiles[(machine_id, norm_key)].version == v:
                return True
        return False

    def save_profile(self, profile: ChannelProfile, machine_id: Optional[str] = None) -> None:
        norm_key = profile.channel_key.lower()
        req_version = profile.version.strip()
        if machine_id:
            self.machine_overrides.add((machine_id, norm_key, req_version))
            self.machine_channel_profiles[(machine_id, norm_key)] = profile
            self.versioned_profiles[(machine_id, norm_key, req_version)] = profile
        else:
            self.channel_profiles[norm_key] = profile
            self.versioned_profiles[(None, norm_key, req_version)] = profile

    def record_profile_usage(
        self, machine_id: str, channel_key: str, version: str, profile: ChannelProfile
    ) -> None:
        norm_key = channel_key.lower()
        if self.has_machine_override(machine_id, norm_key, version):
            self.versioned_profiles.setdefault((machine_id, norm_key, version), profile)
        else:
            self.versioned_profiles.setdefault((None, norm_key, version), profile)

    def get_profile(
        self,
        channel_key: str,
        machine_id: Optional[str] = None,
        version: Optional[str] = None,
    ) -> Optional[ChannelProfile]:
        norm_key = channel_key.lower()
        if version is not None and isinstance(version, str) and version.strip():
            v = version.strip()
            if machine_id and (machine_id, norm_key, v) in self.versioned_profiles:
                return self.versioned_profiles[(machine_id, norm_key, v)]
            if (None, norm_key, v) in self.versioned_profiles:
                return self.versioned_profiles[(None, norm_key, v)]
            if machine_id and (machine_id, norm_key) in self.machine_channel_profiles:
                active_m = self.machine_channel_profiles[(machine_id, norm_key)]
                if active_m.version == v:
                    return active_m
            if norm_key in self.channel_profiles:
                active_g = self.channel_profiles[norm_key]
                if active_g.version == v:
                    return active_g
            return None

        if machine_id and (machine_id, norm_key) in self.machine_channel_profiles:
            return self.machine_channel_profiles[(machine_id, norm_key)]
        return self.channel_profiles.get(norm_key)


class TelemetryService:
    """In-process telemetry ingestion and validation against source bindings and channel profiles."""

    def __init__(
        self,
        asset_service: AssetService,
        repository: Optional[object] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._asset_service = asset_service
        self._repo = repository or TestOnlyInMemoryTelemetryRepository()
        self._clock: Callable[[], datetime] = clock or (lambda: datetime.now(timezone.utc))
        for default_profile in (
            DEFAULT_SIMULATED_RPM_PROFILE,
            DEFAULT_SIMULATED_TEMPERATURE_PROFILE,
            DEFAULT_SIMULATED_VIBRATION_PROFILE,
            DEFAULT_SIMULATED_CURRENT_PROFILE,
            DEFAULT_SIMULATED_PRESSURE_PROFILE,
        ):
            if self._repo.get_profile(default_profile.channel_key) is None:
                self.register_channel_profile(default_profile)

    def set_clock(self, clock: Callable[[], datetime]) -> None:
        """Set controllable clock for receipt time generation."""
        self._clock = clock

    def has_machine_override(self, machine_id: str, channel_key: str, version: str) -> bool:
        """Check whether a machine has an explicit machine-specific profile for a channel and version."""
        return self._repo.has_machine_override(machine_id, channel_key, version)

    def register_channel_profile(
        self, profile: ChannelProfile, machine_id: Optional[str] = None
    ) -> None:
        """Register or update a versioned channel profile."""
        norm_key = profile.channel_key.lower()
        req_version = profile.version.strip()

        if machine_id:
            if self._repo.has_used_observations(machine_id, norm_key, req_version):
                existing = self._repo.get_profile(norm_key, machine_id=machine_id, version=req_version)
                if existing is None:
                    existing = self._repo.get_profile(norm_key, machine_id=machine_id)
                    if existing is None:
                        existing = self._repo.get_profile(norm_key)

                if existing is not None and existing != profile:
                    raise ValueError(
                        f"Cannot overwrite used profile version '{req_version}' for machine '{machine_id}' "
                        f"with conflicting configuration. Require a new version for configuration changes."
                    )
        else:
            affected_machines = self._repo.get_affected_machines_for_profile(norm_key, req_version)
            global_dependent_machines = {
                m_id
                for m_id in affected_machines
                if not self._repo.has_machine_override(m_id, norm_key, req_version)
            }
            if global_dependent_machines:
                existing_global = self._repo.get_profile(norm_key, version=req_version)
                if existing_global is None:
                    existing_global = self._repo.get_profile(norm_key)

                if existing_global is not None and existing_global != profile:
                    sample_m = sorted(global_dependent_machines)[0]
                    raise ValueError(
                        f"Cannot overwrite used global profile version '{req_version}' with conflicting configuration "
                        f"because machine '{sample_m}' has stored observations relying on this version. "
                        f"Require a new version for configuration changes."
                    )

        self._repo.save_profile(profile, machine_id=machine_id)

    def get_channel_profile(
        self,
        channel_key: str,
        machine_id: Optional[str] = None,
        version: Optional[str] = None,
    ) -> Optional[ChannelProfile]:
        """Retrieve channel profile by channel key, optional machine ID, and optional version."""
        return self._repo.get_profile(channel_key, machine_id=machine_id, version=version)

    def record_quality_issue(
        self,
        *,
        source_id: str,
        machine_id: str,
        channel: str,
        quality: str,
        raw_value: Any = None,
        unit: str = "",
        observed_at: str = "",
        reason: str = "",
        run_scope: str = "live",
    ) -> TelemetryQualityIssue:
        now_dt = self._clock()
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=timezone.utc)
        numeric_raw: Optional[float] = None
        if raw_value is not None and not isinstance(raw_value, bool) and isinstance(raw_value, (int, float)):
            if math.isfinite(raw_value):
                numeric_raw = float(raw_value)
        issue = TelemetryQualityIssue(
            issue_id=f"qi-{uuid.uuid4().hex[:12]}",
            source_id=source_id,
            machine_id=machine_id,
            channel=(channel or "").lower(),
            quality=(quality or "sensor_fault").strip().lower(),
            raw_value=numeric_raw,
            unit=str(unit or ""),
            observed_at=str(observed_at or now_dt.isoformat()),
            recorded_at=now_dt.isoformat(),
            reason=reason or f"Telemetry reading flagged as '{quality}'",
            run_scope=run_scope or "live",
        )
        self._repo.add_quality_issue(issue)
        return issue

    def list_quality_issues(
        self,
        machine_id: str,
        *,
        run_scope: str = "live",
        limit: int = 20,
    ) -> List[TelemetryQualityIssue]:
        return self._repo.list_quality_issues(machine_id, run_scope=run_scope, limit=limit)

    def record_reading(
        self,
        event_id: str,
        source_id: str,
        channel: str,
        value: float,
        unit: str,
        observed_at: str,
        machine_id: Optional[str] = None,
        run_scope: str = "live",
        received_at: Optional[str] = None,
        quality: str = "valid",
    ) -> Tuple[Observation, bool]:
        """Validate and record an incoming telemetry reading."""
        norm_quality = (quality or "valid").strip().lower()
        if norm_quality not in VALID_TELEMETRY_QUALITIES:
            raise ValueError(
                f"Unsupported telemetry quality '{quality}'. Allowed: {sorted(VALID_TELEMETRY_QUALITIES)}"
            )
        if norm_quality != "valid":
            raise ValueError(
                f"Telemetry reading flagged with quality '{norm_quality}' and excluded from valid twin state"
            )

        validate_iso_timestamp(observed_at)
        norm_channel = channel.lower() if isinstance(channel, str) else ""

        if norm_channel == "rpm":
            value = validate_rpm_reading(value, unit)
        elif norm_channel == "temperature":
            value = validate_temperature_reading(value, unit)
        elif norm_channel == "vibration":
            value = validate_vibration_reading(value, unit)
        elif norm_channel == "current":
            value = validate_current_reading(value, unit)
        elif norm_channel == "pressure":
            value = validate_pressure_reading(value, unit)
        else:
            value = validate_finite_number(value, norm_channel or "channel")

        binding = self._asset_service.get_binding(source_id)
        if not binding:
            raise ValueError(f"Unregistered source identity: {source_id}")

        if machine_id is not None and machine_id != binding.machine_id:
            raise ValueError(
                f"Source {source_id} bound to machine {binding.machine_id}, "
                f"conflicts with supplied machine {machine_id}"
            )

        if norm_channel not in binding.permitted_channels:
            raise ValueError(
                f"Channel '{channel}' not permitted for source {source_id}. "
                f"Permitted: {binding.permitted_channels}"
            )

        profile = self.get_channel_profile(norm_channel, machine_id=binding.machine_id)
        if profile is not None:
            if not profile.is_unit_accepted(unit):
                raise ValueError(
                    f"Unit '{unit}' not accepted for channel '{norm_channel}' under profile v{profile.version}"
                )
            if profile.plausibility_bounds is not None and not profile.is_value_plausible(value):
                min_val, max_val = profile.plausibility_bounds
                raise ValueError(
                    f"Value {value} out of plausibility bounds [{min_val}, {max_val}] "
                    f"for channel '{norm_channel}' under profile v{profile.version}"
                )

        existing = self._repo.get_by_key(source_id, run_scope, event_id)
        if existing is not None:
            if (
                existing.channel == norm_channel
                and abs(existing.value - float(value)) < 1e-9
                and existing.unit == unit
                and existing.observed_at == observed_at
                and existing.machine_id == binding.machine_id
            ):
                return existing, True

            raise ValueError(
                f"Conflicting payload for existing event '{event_id}' from source '{source_id}'"
            )

        if received_at is None:
            now_dt = self._clock()
            if now_dt.tzinfo is None:
                now_dt = now_dt.replace(tzinfo=timezone.utc)
            actual_received_at = now_dt.isoformat()
        else:
            validate_iso_timestamp(received_at)
            actual_received_at = received_at

        obs = Observation(
            event_id=event_id,
            source_id=source_id,
            machine_id=binding.machine_id,
            channel=norm_channel,
            value=float(value),
            unit=unit,
            observed_at=observed_at,
            received_at=actual_received_at,
            provenance=binding.source_type,
            run_scope=run_scope,
            profile_version=profile.version if profile else "1.0.0",
            quality="valid",
        )

        self._repo.add_observation(obs)

        effective_profile = profile or self.get_channel_profile(norm_channel)
        if effective_profile is not None:
            self._repo.record_profile_usage(
                binding.machine_id, norm_channel, obs.profile_version or "1.0.0", effective_profile
            )

        return obs, False

    def get_observations(self) -> List[Observation]:
        """Return all recorded observations."""
        return self._repo.list_observations()

    def list_machine_observations(
        self,
        machine_id: str,
        *,
        run_scope: str = "live",
        channel: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Observation]:
        """Return chronological observations for one machine and run scope."""
        return self._repo.list_machine_observations(
            machine_id,
            run_scope=run_scope,
            channel=channel,
            limit=limit,
        )
