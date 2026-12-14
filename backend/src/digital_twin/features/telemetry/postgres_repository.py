"""PostgreSQL repository implementation for telemetry observations and versioned channel profiles."""

from __future__ import annotations

import json
from typing import Any, List, Optional, Set, Tuple

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.telemetry.service import (
    ChannelProfile,
    Observation,
    TelemetryQualityIssue,
    validate_iso_timestamp,
)


def _row_to_profile(row: Tuple[Any, ...]) -> ChannelProfile:
    aliases = row[5] if isinstance(row[5], list) else json.loads(row[5])
    bounds_raw = row[7]
    if isinstance(bounds_raw, str):
        bounds_raw = json.loads(bounds_raw)
    bounds = (float(bounds_raw[0]), float(bounds_raw[1])) if bounds_raw is not None else None
    return ChannelProfile(
        channel_key=row[1],
        version=row[2],
        canonical_unit=row[4],
        accepted_unit_aliases=tuple(aliases),
        expected_reporting_interval_seconds=float(row[6]),
        plausibility_bounds=bounds,
        measurement_quantity=row[8],
        measurement_point=row[9],
        axis=row[10],
        aggregation_window_seconds=float(row[11]) if row[11] is not None else None,
    )


class PostgresTelemetryRepository:
    """PostgreSQL-backed telemetry history and channel profile repository."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def get_by_key(
        self, source_id: str, run_scope: str, event_id: str
    ) -> Optional[Observation]:
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT event_id, source_id, machine_id, channel, value, unit,
                       observed_at_raw, received_at_raw, provenance, run_scope, profile_version, quality
                FROM telemetry_observations
                WHERE source_id = %s AND run_scope = %s AND event_id = %s
                """,
                (source_id, run_scope, event_id),
            ).fetchone()
        if row is None:
            return None
        return Observation(
            event_id=row[0],
            source_id=row[1],
            machine_id=row[2],
            channel=row[3],
            value=float(row[4]),
            unit=row[5],
            observed_at=row[6],
            received_at=row[7],
            provenance=row[8],
            run_scope=row[9],
            profile_version=row[10],
            quality=row[11] or "valid",
        )

    def add_observation(self, obs: Observation) -> None:
        obs_dt = validate_iso_timestamp(obs.observed_at)
        recv_dt = validate_iso_timestamp(obs.received_at)
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO telemetry_observations (
                    source_id, run_scope, event_id, machine_id, channel, value, unit,
                    observed_at, received_at, observed_at_raw, received_at_raw,
                    provenance, profile_version, quality
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    obs.source_id,
                    obs.run_scope,
                    obs.event_id,
                    obs.machine_id,
                    obs.channel,
                    obs.value,
                    obs.unit,
                    obs_dt,
                    recv_dt,
                    obs.observed_at,
                    obs.received_at,
                    obs.provenance,
                    obs.profile_version,
                    obs.quality,
                ),
            )

    def add_quality_issue(self, issue: TelemetryQualityIssue) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO telemetry_quality_issues (
                    issue_id, source_id, machine_id, channel, quality, raw_value,
                    unit, observed_at, recorded_at, reason, run_scope
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (issue_id) DO NOTHING
                """,
                (
                    issue.issue_id,
                    issue.source_id,
                    issue.machine_id,
                    issue.channel,
                    issue.quality,
                    issue.raw_value,
                    issue.unit,
                    issue.observed_at,
                    issue.recorded_at,
                    issue.reason,
                    issue.run_scope,
                ),
            )

    def list_quality_issues(
        self,
        machine_id: str,
        *,
        run_scope: str = "live",
        limit: int = 20,
    ) -> List[TelemetryQualityIssue]:
        scope = run_scope or "live"
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT issue_id, source_id, machine_id, channel, quality, raw_value,
                       unit, observed_at, recorded_at, reason, run_scope
                FROM telemetry_quality_issues
                WHERE machine_id = %s AND run_scope = %s
                ORDER BY recorded_at DESC
                LIMIT %s
                """,
                (machine_id, scope, max(1, limit)),
            ).fetchall()
        return [
            TelemetryQualityIssue(
                issue_id=r[0],
                source_id=r[1],
                machine_id=r[2],
                channel=r[3],
                quality=r[4],
                raw_value=float(r[5]) if r[5] is not None else None,
                unit=r[6],
                observed_at=r[7],
                recorded_at=r[8],
                reason=r[9],
                run_scope=r[10],
            )
            for r in rows
        ]

    def list_observations(self) -> List[Observation]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT event_id, source_id, machine_id, channel, value, unit,
                       observed_at_raw, received_at_raw, provenance, run_scope, profile_version, quality
                FROM telemetry_observations
                ORDER BY seq ASC
                """
            ).fetchall()
        return [
            Observation(
                event_id=r[0],
                source_id=r[1],
                machine_id=r[2],
                channel=r[3],
                value=float(r[4]),
                unit=r[5],
                observed_at=r[6],
                received_at=r[7],
                provenance=r[8],
                run_scope=r[9],
                profile_version=r[10],
                quality=r[11] or "valid",
            )
            for r in rows
        ]

    def list_machine_observations(
        self,
        machine_id: str,
        *,
        run_scope: str = "live",
        channel: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Observation]:
        scope = run_scope or "live"
        with self._db.transaction() as conn:
            if channel is not None:
                rows = conn.execute(
                    """
                    SELECT event_id, source_id, machine_id, channel, value, unit,
                           observed_at_raw, received_at_raw, provenance, run_scope, profile_version, quality
                    FROM telemetry_observations
                    WHERE machine_id = %s
                      AND run_scope = %s
                      AND LOWER(channel) = %s
                    ORDER BY observed_at ASC, seq ASC
                    """,
                    (machine_id, scope, channel.lower()),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT event_id, source_id, machine_id, channel, value, unit,
                           observed_at_raw, received_at_raw, provenance, run_scope, profile_version, quality
                    FROM telemetry_observations
                    WHERE machine_id = %s
                      AND run_scope = %s
                    ORDER BY observed_at ASC, seq ASC
                    """,
                    (machine_id, scope),
                ).fetchall()
        obs_list = [
            Observation(
                event_id=r[0],
                source_id=r[1],
                machine_id=r[2],
                channel=r[3],
                value=float(r[4]),
                unit=r[5],
                observed_at=r[6],
                received_at=r[7],
                provenance=r[8],
                run_scope=r[9],
                profile_version=r[10],
                quality=r[11] or "valid",
            )
            for r in rows
        ]
        if limit is not None and limit > 0 and len(obs_list) > limit:
            return obs_list[-limit:]
        return obs_list

    def has_used_observations(self, machine_id: str, channel_key: str, version: str) -> bool:
        norm_key = channel_key.lower()
        req_version = version.strip()
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM telemetry_observations
                WHERE machine_id = %s
                  AND LOWER(channel) = %s
                  AND COALESCE(NULLIF(profile_version, ''), '1.0.0') = %s
                LIMIT 1
                """,
                (machine_id, norm_key, req_version),
            ).fetchone()
        return row is not None

    def get_affected_machines_for_profile(self, channel_key: str, version: str) -> Set[str]:
        norm_key = channel_key.lower()
        req_version = version.strip()
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT machine_id FROM telemetry_observations
                WHERE LOWER(channel) = %s
                  AND COALESCE(NULLIF(profile_version, ''), '1.0.0') = %s
                """,
                (norm_key, req_version),
            ).fetchall()
        return {r[0] for r in rows}

    def has_machine_override(self, machine_id: str, channel_key: str, version: str) -> bool:
        norm_key = channel_key.lower()
        v = version.strip()
        scope_key = f"machine:{machine_id}"
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM channel_profiles
                WHERE scope_key = %s AND channel_key = %s AND version = %s
                LIMIT 1
                """,
                (scope_key, norm_key, v),
            ).fetchone()
        return row is not None

    def save_profile(
        self, profile: ChannelProfile, machine_id: Optional[str] = None, make_active: bool = True
    ) -> None:
        norm_key = profile.channel_key.lower()
        req_version = profile.version.strip()
        scope_key = f"machine:{machine_id}" if machine_id else "__global__"
        is_override = bool(machine_id)
        aliases_json = json.dumps(list(profile.accepted_unit_aliases))
        bounds_json = (
            json.dumps([profile.plausibility_bounds[0], profile.plausibility_bounds[1]])
            if profile.plausibility_bounds is not None
            else None
        )

        with self._db.transaction() as conn:
            if make_active:
                conn.execute(
                    """
                    UPDATE channel_profiles
                    SET is_active = FALSE
                    WHERE scope_key = %s AND channel_key = %s AND is_active = TRUE
                    """,
                    (scope_key, norm_key),
                )
            conn.execute(
                """
                INSERT INTO channel_profiles (
                    scope_key, channel_key, version, is_active, is_machine_override, machine_id,
                    canonical_unit, accepted_unit_aliases_json, expected_reporting_interval_seconds,
                    plausibility_bounds_json, measurement_quantity, measurement_point, axis,
                    aggregation_window_seconds
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s::jsonb, %s, %s, %s, %s)
                ON CONFLICT (scope_key, channel_key, version) DO UPDATE SET
                    is_active = EXCLUDED.is_active OR channel_profiles.is_active,
                    canonical_unit = EXCLUDED.canonical_unit,
                    accepted_unit_aliases_json = EXCLUDED.accepted_unit_aliases_json,
                    expected_reporting_interval_seconds = EXCLUDED.expected_reporting_interval_seconds,
                    plausibility_bounds_json = EXCLUDED.plausibility_bounds_json,
                    measurement_quantity = EXCLUDED.measurement_quantity,
                    measurement_point = EXCLUDED.measurement_point,
                    axis = EXCLUDED.axis,
                    aggregation_window_seconds = EXCLUDED.aggregation_window_seconds
                """,
                (
                    scope_key,
                    norm_key,
                    req_version,
                    make_active,
                    is_override,
                    machine_id,
                    profile.canonical_unit,
                    aliases_json,
                    profile.expected_reporting_interval_seconds,
                    bounds_json,
                    profile.measurement_quantity,
                    profile.measurement_point,
                    profile.axis,
                    profile.aggregation_window_seconds,
                ),
            )

    def record_profile_usage(
        self, machine_id: str, channel_key: str, version: str, profile: ChannelProfile
    ) -> None:
        norm_key = channel_key.lower()
        v = version.strip()
        is_override = self.has_machine_override(machine_id, norm_key, v)
        scope_key = f"machine:{machine_id}" if is_override else "__global__"
        aliases_json = json.dumps(list(profile.accepted_unit_aliases))
        bounds_json = (
            json.dumps([profile.plausibility_bounds[0], profile.plausibility_bounds[1]])
            if profile.plausibility_bounds is not None
            else None
        )
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO channel_profiles (
                    scope_key, channel_key, version, is_active, is_machine_override, machine_id,
                    canonical_unit, accepted_unit_aliases_json, expected_reporting_interval_seconds,
                    plausibility_bounds_json, measurement_quantity, measurement_point, axis,
                    aggregation_window_seconds
                )
                VALUES (%s, %s, %s, FALSE, %s, %s, %s, %s::jsonb, %s, %s::jsonb, %s, %s, %s, %s)
                ON CONFLICT (scope_key, channel_key, version) DO NOTHING
                """,
                (
                    scope_key,
                    norm_key,
                    v,
                    is_override,
                    machine_id if is_override else None,
                    profile.canonical_unit,
                    aliases_json,
                    profile.expected_reporting_interval_seconds,
                    bounds_json,
                    profile.measurement_quantity,
                    profile.measurement_point,
                    profile.axis,
                    profile.aggregation_window_seconds,
                ),
            )

    def get_profile(
        self,
        channel_key: str,
        machine_id: Optional[str] = None,
        version: Optional[str] = None,
    ) -> Optional[ChannelProfile]:
        norm_key = channel_key.lower()
        cols = (
            "scope_key, channel_key, version, is_active, canonical_unit, "
            "accepted_unit_aliases_json, expected_reporting_interval_seconds, "
            "plausibility_bounds_json, measurement_quantity, measurement_point, axis, "
            "aggregation_window_seconds"
        )
        with self._db.transaction() as conn:
            if version is not None and isinstance(version, str) and version.strip():
                v = version.strip()
                if machine_id:
                    row = conn.execute(
                        f"SELECT {cols} FROM channel_profiles WHERE scope_key = %s AND channel_key = %s AND version = %s",
                        (f"machine:{machine_id}", norm_key, v),
                    ).fetchone()
                    if row is not None:
                        return _row_to_profile(row)
                row = conn.execute(
                    f"SELECT {cols} FROM channel_profiles WHERE scope_key = '__global__' AND channel_key = %s AND version = %s",
                    (norm_key, v),
                ).fetchone()
                return _row_to_profile(row) if row is not None else None

            if machine_id:
                row = conn.execute(
                    f"SELECT {cols} FROM channel_profiles WHERE scope_key = %s AND channel_key = %s AND is_active = TRUE",
                    (f"machine:{machine_id}", norm_key),
                ).fetchone()
                if row is not None:
                    return _row_to_profile(row)
            row = conn.execute(
                f"SELECT {cols} FROM channel_profiles WHERE scope_key = '__global__' AND channel_key = %s AND is_active = TRUE",
                (norm_key,),
            ).fetchone()
            return _row_to_profile(row) if row is not None else None
