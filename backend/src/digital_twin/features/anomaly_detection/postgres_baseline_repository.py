"""PostgreSQL repository implementation for versioned baselines and activation history."""

from __future__ import annotations

import dataclasses
import json
from typing import Any, Dict, List, Optional, Tuple

import psycopg

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.anomaly_detection.baselines import BaselineCandidate


def _json_list(val: Any) -> Tuple[str, ...]:
    items = val if isinstance(val, list) else json.loads(val)
    return tuple(str(x) for x in items)


def _row_to_baseline(row: Tuple[Any, ...]) -> BaselineCandidate:
    return BaselineCandidate(
        baseline_id=row[0],
        version=row[1],
        machine_id=row[2],
        operating_regime=row[3],
        channel=row[4],
        profile_version=row[5],
        feature_name=row[6],
        median=float(row[7]),
        mad=float(row[8]),
        training_window_ids=_json_list(row[9]),
        training_episode_ids=_json_list(row[10]),
        window_count=int(row[11]),
        episode_count=int(row[12]),
        status=row[13],
        created_at=row[14],
        scale_floor=float(row[15]),
        review_status=row[16],
        reviewer_user_id=row[17],
        reviewed_at=row[18],
        review_rationale=row[19],
        activated_at=row[20],
        activated_by=row[21],
        previous_version=row[22],
    )


_BASELINE_COLS = (
    "baseline_id, version, machine_id, operating_regime, channel, profile_version, "
    "feature_name, median, mad, training_window_ids_json, training_episode_ids_json, "
    "window_count, episode_count, status, created_at, scale_floor, review_status, "
    "reviewer_user_id, reviewed_at, review_rationale, activated_at, activated_by, previous_version"
)


class PostgresBaselineRepository:
    """PostgreSQL-backed repository for versioned baselines and activation history."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    @property
    def activation_history(self) -> List[Dict[str, Any]]:
        """Query full historical activation log ordered chronologically."""
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT baseline_id, version, machine_id, operating_regime, channel,
                       profile_version, activated_by, activated_at, previous_version,
                       training_window_ids_json, training_episode_ids_json
                FROM baseline_activation_history
                ORDER BY id ASC
                """
            ).fetchall()
        return [
            {
                "baseline_id": r[0],
                "version": r[1],
                "machine_id": r[2],
                "operating_regime": r[3],
                "channel": r[4],
                "profile_version": r[5],
                "activated_by": r[6],
                "activated_at": r[7],
                "previous_version": r[8],
                "training_window_ids": _json_list(r[9]),
                "training_episode_ids": _json_list(r[10]),
            }
            for r in rows
        ]

    def save_candidate(self, candidate: BaselineCandidate) -> BaselineCandidate:
        sanitized = dataclasses.replace(
            candidate,
            status="candidate",
            review_status="unreviewed",
            reviewer_user_id=None,
            reviewed_at=None,
            review_rationale=None,
            activated_at=None,
            activated_by=None,
            previous_version=None,
        )
        with self._db.transaction() as conn:
            try:
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO baselines (
                            baseline_id, version, machine_id, operating_regime, channel,
                            profile_version, feature_name, median, mad,
                            training_window_ids_json, training_episode_ids_json,
                            window_count, episode_count, status, created_at, scale_floor,
                            review_status, reviewer_user_id, reviewed_at, review_rationale,
                            activated_at, activated_by, previous_version
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            sanitized.baseline_id,
                            sanitized.version,
                            sanitized.machine_id,
                            sanitized.operating_regime,
                            sanitized.channel,
                            sanitized.profile_version,
                            sanitized.feature_name,
                            sanitized.median,
                            sanitized.mad,
                            json.dumps(list(sanitized.training_window_ids)),
                            json.dumps(list(sanitized.training_episode_ids)),
                            sanitized.window_count,
                            sanitized.episode_count,
                            sanitized.status,
                            sanitized.created_at,
                            sanitized.scale_floor,
                            sanitized.review_status,
                            sanitized.reviewer_user_id,
                            sanitized.reviewed_at,
                            sanitized.review_rationale,
                            sanitized.activated_at,
                            sanitized.activated_by,
                            sanitized.previous_version,
                        ),
                    )
            except psycopg.errors.UniqueViolation as exc:
                raise ValueError(
                    f"Baseline candidate '{sanitized.baseline_id}' version '{sanitized.version}' already exists"
                ) from exc
        return sanitized

    def get_candidate(self, baseline_id: str, version: str) -> Optional[BaselineCandidate]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"SELECT {_BASELINE_COLS} FROM baselines WHERE baseline_id = %s AND version = %s",
                (baseline_id, version),
            ).fetchone()
        return _row_to_baseline(row) if row is not None else None

    def update_baseline(self, candidate: BaselineCandidate) -> BaselineCandidate:
        with self._db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE baselines SET
                    status = %s,
                    review_status = %s,
                    reviewer_user_id = %s,
                    reviewed_at = %s,
                    review_rationale = %s,
                    activated_at = %s,
                    activated_by = %s,
                    previous_version = %s
                WHERE baseline_id = %s AND version = %s
                """,
                (
                    candidate.status,
                    candidate.review_status,
                    candidate.reviewer_user_id,
                    candidate.reviewed_at,
                    candidate.review_rationale,
                    candidate.activated_at,
                    candidate.activated_by,
                    candidate.previous_version,
                    candidate.baseline_id,
                    candidate.version,
                ),
            )
            if cur.rowcount == 0:
                raise ValueError(
                    f"Baseline candidate '{candidate.baseline_id}' version '{candidate.version}' not found"
                )
        return candidate

    def get_active_baseline(
        self,
        machine_id: str,
        operating_regime: str,
        channel: str,
        profile_version: str,
    ) -> Optional[BaselineCandidate]:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"""
                SELECT {_BASELINE_COLS}
                FROM baselines
                WHERE machine_id = %s
                  AND LOWER(operating_regime) = %s
                  AND LOWER(channel) = %s
                  AND profile_version = %s
                  AND status = 'active'
                LIMIT 1
                """,
                (
                    machine_id,
                    operating_regime.strip().lower(),
                    channel.strip().lower(),
                    profile_version.strip(),
                ),
            ).fetchone()
        return _row_to_baseline(row) if row is not None else None

    def activate_baseline(
        self,
        baseline_id: str,
        version: str,
        activated_by: str,
        activated_at: str,
    ) -> BaselineCandidate:
        with self._db.transaction() as conn:
            row = conn.execute(
                f"SELECT {_BASELINE_COLS} FROM baselines WHERE baseline_id = %s AND version = %s FOR UPDATE",
                (baseline_id, version),
            ).fetchone()
            if row is None:
                raise ValueError(f"Baseline '{baseline_id}' version '{version}' not found")
            candidate = _row_to_baseline(row)

            prev_row = conn.execute(
                """
                SELECT baseline_id, version FROM baselines
                WHERE machine_id = %s
                  AND LOWER(operating_regime) = %s
                  AND LOWER(channel) = %s
                  AND profile_version = %s
                  AND status = 'active'
                FOR UPDATE
                """,
                (
                    candidate.machine_id,
                    candidate.operating_regime.strip().lower(),
                    candidate.channel.strip().lower(),
                    candidate.profile_version.strip(),
                ),
            ).fetchone()

            prev_version: Optional[str] = None
            if prev_row is not None:
                prev_bid, prev_ver = prev_row[0], prev_row[1]
                conn.execute(
                    "UPDATE baselines SET status = 'retired' WHERE baseline_id = %s AND version = %s",
                    (prev_bid, prev_ver),
                )
                prev_version = prev_ver

            conn.execute(
                """
                UPDATE baselines SET
                    status = 'active',
                    activated_by = %s,
                    activated_at = %s,
                    previous_version = %s
                WHERE baseline_id = %s AND version = %s
                """,
                (activated_by, activated_at, prev_version, baseline_id, version),
            )

            conn.execute(
                """
                INSERT INTO baseline_activation_history (
                    baseline_id, version, machine_id, operating_regime, channel,
                    profile_version, activated_by, activated_at, previous_version,
                    training_window_ids_json, training_episode_ids_json
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
                """,
                (
                    baseline_id,
                    version,
                    candidate.machine_id,
                    candidate.operating_regime,
                    candidate.channel,
                    candidate.profile_version,
                    activated_by,
                    activated_at,
                    prev_version,
                    json.dumps(list(candidate.training_window_ids)),
                    json.dumps(list(candidate.training_episode_ids)),
                ),
            )

        return dataclasses.replace(
            candidate,
            status="active",
            activated_by=activated_by,
            activated_at=activated_at,
            previous_version=prev_version,
        )

    def list_baselines(
        self,
        machine_id: str,
        operating_regime: Optional[str] = None,
        channel: Optional[str] = None,
    ) -> List[BaselineCandidate]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                f"SELECT {_BASELINE_COLS} FROM baselines WHERE machine_id = %s ORDER BY created_at ASC, version ASC",
                (machine_id,),
            ).fetchall()
        results: List[BaselineCandidate] = []
        for row in rows:
            b = _row_to_baseline(row)
            if (
                operating_regime is not None
                and b.operating_regime.strip().lower() != operating_regime.strip().lower()
            ):
                continue
            if channel is not None and b.channel.strip().lower() != channel.strip().lower():
                continue
            results.append(b)
        return results
