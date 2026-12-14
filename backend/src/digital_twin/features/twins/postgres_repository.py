"""PostgreSQL repository implementation for projected digital twin channel snapshots."""

from __future__ import annotations

from typing import Optional

from digital_twin.app.db import PostgresDatabase
from digital_twin.features.twins.service import ChannelSnapshot, TwinState


class PostgresTwinRepository:
    """PostgreSQL-backed digital twin current snapshot repository."""

    def __init__(self, db: PostgresDatabase) -> None:
        self._db = db

    def get_twin_state(self, machine_id: str, run_scope: str = "live") -> Optional[TwinState]:
        scope = run_scope or "live"
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT channel, value, unit, observed_at, source_id, provenance,
                       event_id, received_at, freshness, quality
                FROM twin_channel_snapshots
                WHERE machine_id = %s AND run_scope = %s
                ORDER BY channel ASC
                """,
                (machine_id, scope),
            ).fetchall()
        if not rows:
            return None
        channels = {
            r[0]: ChannelSnapshot(
                channel=r[0],
                value=float(r[1]) if r[1] is not None else None,
                unit=r[2],
                observed_at=r[3],
                source_id=r[4],
                provenance=r[5],
                event_id=r[6],
                received_at=r[7],
                freshness=r[8],
                quality=r[9] or "valid",
            )
            for r in rows
        }
        return TwinState(machine_id=machine_id, run_scope=scope, channels=channels)

    def save_channel_snapshot(
        self, machine_id: str, run_scope: str, snapshot: ChannelSnapshot
    ) -> TwinState:
        scope = run_scope or "live"
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO twin_channel_snapshots (
                    machine_id, run_scope, channel, value, unit, observed_at,
                    received_at, source_id, provenance, event_id, freshness, quality
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (machine_id, run_scope, channel) DO UPDATE SET
                    value = EXCLUDED.value,
                    unit = EXCLUDED.unit,
                    observed_at = EXCLUDED.observed_at,
                    received_at = EXCLUDED.received_at,
                    source_id = EXCLUDED.source_id,
                    provenance = EXCLUDED.provenance,
                    event_id = EXCLUDED.event_id,
                    freshness = EXCLUDED.freshness,
                    quality = EXCLUDED.quality
                """,
                (
                    machine_id,
                    scope,
                    snapshot.channel,
                    snapshot.value,
                    snapshot.unit,
                    snapshot.observed_at,
                    snapshot.received_at,
                    snapshot.source_id,
                    snapshot.provenance,
                    snapshot.event_id,
                    snapshot.freshness,
                    snapshot.quality,
                ),
            )
        state = self.get_twin_state(machine_id, scope)
        return state or TwinState(machine_id=machine_id, run_scope=scope, channels={snapshot.channel: snapshot})
