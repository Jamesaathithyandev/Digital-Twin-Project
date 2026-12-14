"""Controlled replay fixture and replay observation structures.

CDT Stage 04 · Checkpoint 04A (Document 008 §§2, 8 & Document 032 Stage 04):
- Replays observations strictly into designated replay run scopes.
- Enforces run_scope != 'live' to guarantee replay never modifies live twin snapshot.
- Keeps multiple replay run scopes completely independent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Iterable, List, Optional

if TYPE_CHECKING:
    from digital_twin.app.wiring import DigitalTwinApp
    from digital_twin.features.telemetry.service import Observation


@dataclass(frozen=True)
class ReplayReading:
    """Controlled specification for replaying a single observation."""

    event_id: str
    source_id: str
    channel: str
    value: float
    unit: str
    observed_at: str
    machine_id: Optional[str] = None


class ControlledReplayFixture:
    """Controlled internal replay fixture for testing the replay path.

    CDT Stage 04 · Checkpoint 04A (Document 008 §§2, 8 & Document 032 Stage 04):
    - Replays observations strictly into designated replay run scopes.
    - Guarantees replay never modifies live twin snapshot.
    - Keeps multiple replay run scopes completely independent.
    """

    def __init__(self, app: DigitalTwinApp) -> None:
        self._app = app

    def replay_reading(
        self,
        reading: ReplayReading,
        run_scope: str,
        credential: Optional[str] = None,
    ) -> Observation:
        """Ingest a single replay reading into the target run_scope."""
        if not run_scope or not isinstance(run_scope, str) or run_scope.strip().lower() == "live":
            raise ValueError("Replay run_scope must be a non-empty string distinct from 'live'")

        return self._app.ingest_reading(
            event_id=reading.event_id,
            source_id=reading.source_id,
            channel=reading.channel,
            value=reading.value,
            unit=reading.unit,
            observed_at=reading.observed_at,
            machine_id=reading.machine_id,
            run_scope=run_scope.strip(),
            credential=credential,
        )

    def replay_stream(
        self,
        readings: Iterable[ReplayReading],
        run_scope: str,
        credential: Optional[str] = None,
    ) -> List[Observation]:
        """Ingest an ordered sequence of replay readings into the target run_scope."""
        observations: List[Observation] = []
        for r in readings:
            obs = self.replay_reading(r, run_scope=run_scope, credential=credential)
            observations.append(obs)
        return observations
