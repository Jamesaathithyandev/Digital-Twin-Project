"""Unit tests for run scope separation and replay isolation.

CDT Stage 04 · Checkpoint 04A (Document 008 §§2, 8 & Document 032 Stage 04):
- Separates twin state by machine and run scope.
- Keeps browser and HTTP twin reads strictly on the live scope.
- Uses controlled internal replay fixture to test the replay path.
- Ingests a live RPM reading and then a replay reading with a later observation time
  and a different value for the same machine.
- Verifies that live backend read and HTTP response still show the live value.
- Verifies that the replay value is available only in its own scope.
- Tests that two replay scopes also remain independent.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from typing import Dict, Optional

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.simulation.replay import ControlledReplayFixture, ReplayReading
from digital_twin.features.twins.api import HttpResponse


class HttpTestClient:
    """In-memory HTTP test client for local adapter verification."""

    def __init__(self, app: DigitalTwinHttpApp) -> None:
        self.app = app

    def get(
        self,
        path: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> HttpResponse:
        return self.app.handle("GET", path, headers=headers)


class TestReplayIsolation(unittest.TestCase):
    """Test suite for twin state separation by machine and run scope."""

    def setUp(self) -> None:
        self.t0 = datetime(2026, 11, 24, 16, 0, 0, tzinfo=timezone.utc)
        self.current_time = self.t0
        self.clock = lambda: self.current_time

        self.app = DigitalTwinApp(clock=self.clock)
        self.http_app = DigitalTwinHttpApp(self.app)
        self.http_client = HttpTestClient(self.http_app)
        self.replay_fixture = ControlledReplayFixture(self.app)

        # 1. Register organization and admin session
        self.org_id = "org_motor_corp"
        self.app.register_organization(self.org_id, "Motor Corp")

        self.admin = self.app.register_user("admin-01", "admin@motorcorp.com", "Admin MotorCorp")
        self.app.set_user_credentials("admin-01", "admin-pass-01")
        self.app.add_user_to_organization("admin-01", self.org_id, role="organization_admin")
        self.session = self.app.sign_in("admin-01", "admin-pass-01", ttl_seconds=3600)
        self.session_token = self.session.session_token

        # 2. Register machine and bind simulated source with 4 channels
        self.machine_id = "machine-lathe-01"
        self.app.register_machine(
            machine_id=self.machine_id,
            tenant_id=self.org_id,
            display_name="MotorCorp Lathe 01",
            session_token=self.session_token,
        )

        self.source_id = "sensor-sim-01"
        self.cred = "cred-secret-01"
        self.app.bind_source(
            source_id=self.source_id,
            machine_id=self.machine_id,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            session_token=self.session_token,
            credential=self.cred,
        )

    def test_live_and_replay_isolation_for_same_machine(self) -> None:
        """For the same machine, ingest live reading then replay reading with later time and different value.

        Verify live backend read and HTTP response still show the live value,
        and replay value is available only in its own scope.
        """
        # 1. Ingest live RPM reading
        self.current_time = self.t0
        live_obs = self.app.ingest_reading(
            event_id="evt-rpm-live-100",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            run_scope="live",
            credential=self.cred,
        )
        self.assertEqual(live_obs.run_scope, "live")

        # Verify live backend read immediately shows live value
        live_twin = self.app.get_twin_state(self.machine_id, session_token=self.session_token)
        self.assertIsNotNone(live_twin)
        self.assertEqual(live_twin.run_scope, "live")
        self.assertIn("rpm", live_twin.channels)
        self.assertEqual(live_twin.channels["rpm"].value, 1750.0)
        self.assertEqual(live_twin.channels["rpm"].observed_at, "2026-11-24T16:00:00Z")

        # Verify HTTP response shows live value
        http_resp = self.http_client.get(
            f"/v1/machines/{self.machine_id}/twin",
            headers={"Authorization": f"Bearer {self.session_token}"},
        )
        self.assertEqual(http_resp.status_code, 200)
        http_data = http_resp.json()
        self.assertEqual(http_data["channels"]["rpm"]["value"], 1750.0)
        self.assertEqual(http_data["channels"]["rpm"]["observed_at"], "2026-11-24T16:00:00Z")

        # 2. Ingest a replay reading with a LATER observation time and a DIFFERENT value
        replay_reading = ReplayReading(
            event_id="evt-rpm-replay-200",
            source_id=self.source_id,
            channel="rpm",
            value=1825.0,  # Different value
            unit="RPM",
            observed_at="2026-11-24T16:05:00Z",  # 5 minutes later observation time!
            machine_id=self.machine_id,
        )
        replay_scope = "replay-run-alpha"
        replay_obs = self.replay_fixture.replay_reading(
            reading=replay_reading,
            run_scope=replay_scope,
            credential=self.cred,
        )
        self.assertEqual(replay_obs.run_scope, replay_scope)
        self.assertEqual(replay_obs.value, 1825.0)

        # 3. VERIFY LIVE BACKEND READ STILL SHOWS LIVE VALUE (unmodified!)
        live_twin_after = self.app.get_twin_state(
            self.machine_id, session_token=self.session_token, run_scope="live"
        )
        self.assertIsNotNone(live_twin_after)
        self.assertEqual(live_twin_after.run_scope, "live")
        self.assertEqual(
            live_twin_after.channels["rpm"].value,
            1750.0,
            "Live twin read must not be modified by replay reading",
        )
        self.assertEqual(
            live_twin_after.channels["rpm"].observed_at,
            "2026-11-24T16:00:00Z",
            "Live twin timestamp must stay at live observation time",
        )

        # Also verify default parameter call (run_scope omitted) reads live scope
        live_twin_default = self.app.get_twin_state(
            self.machine_id, session_token=self.session_token
        )
        self.assertEqual(live_twin_default.channels["rpm"].value, 1750.0)

        # 4. VERIFY HTTP RESPONSE STILL SHOWS LIVE VALUE
        http_resp_after = self.http_client.get(
            f"/v1/machines/{self.machine_id}/twin",
            headers={"Authorization": f"Bearer {self.session_token}"},
        )
        self.assertEqual(http_resp_after.status_code, 200)
        http_data_after = http_resp_after.json()
        self.assertEqual(
            http_data_after["channels"]["rpm"]["value"],
            1750.0,
            "HTTP twin read must stay on live scope and preserve live value",
        )
        self.assertEqual(
            http_data_after["channels"]["rpm"]["observed_at"],
            "2026-11-24T16:00:00Z",
        )

        # 5. VERIFY REPLAY VALUE IS AVAILABLE ONLY IN ITS OWN SCOPE
        replay_twin = self.app.get_twin_state(
            self.machine_id,
            session_token=self.session_token,
            run_scope=replay_scope,
        )
        self.assertIsNotNone(replay_twin)
        self.assertEqual(replay_twin.run_scope, replay_scope)
        self.assertEqual(
            replay_twin.channels["rpm"].value,
            1825.0,
            "Replay twin state must reflect the replay reading value in its own scope",
        )
        self.assertEqual(
            replay_twin.channels["rpm"].observed_at,
            "2026-11-24T16:05:00Z",
            "Replay twin state must reflect the replay observation timestamp",
        )

    def test_two_replay_scopes_remain_independent(self) -> None:
        """Two replay scopes remain completely independent of each other and of live scope."""
        # 1. Live reading
        self.app.ingest_reading(
            event_id="evt-rpm-live",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            run_scope="live",
            credential=self.cred,
        )

        # 2. Replay scope 1 reading
        scope1 = "replay-exp-01"
        self.replay_fixture.replay_reading(
            ReplayReading(
                event_id="evt-rpm-rep1",
                source_id=self.source_id,
                channel="rpm",
                value=1820.0,
                unit="RPM",
                observed_at="2026-11-24T16:05:00Z",
            ),
            run_scope=scope1,
            credential=self.cred,
        )

        # 3. Replay scope 2 reading with different value and even later time
        scope2 = "replay-exp-02"
        self.replay_fixture.replay_reading(
            ReplayReading(
                event_id="evt-rpm-rep2",
                source_id=self.source_id,
                channel="rpm",
                value=1610.0,
                unit="RPM",
                observed_at="2026-11-24T16:10:00Z",
            ),
            run_scope=scope2,
            credential=self.cred,
        )

        # Check Scope 2
        twin_scope2 = self.app.get_twin_state(
            self.machine_id, session_token=self.session_token, run_scope=scope2
        )
        self.assertIsNotNone(twin_scope2)
        self.assertEqual(twin_scope2.channels["rpm"].value, 1610.0)
        self.assertEqual(twin_scope2.channels["rpm"].observed_at, "2026-11-24T16:10:00Z")
        self.assertEqual(twin_scope2.run_scope, scope2)

        # Check Scope 1 is completely unaffected by Scope 2
        twin_scope1 = self.app.get_twin_state(
            self.machine_id, session_token=self.session_token, run_scope=scope1
        )
        self.assertIsNotNone(twin_scope1)
        self.assertEqual(twin_scope1.channels["rpm"].value, 1820.0)
        self.assertEqual(twin_scope1.channels["rpm"].observed_at, "2026-11-24T16:05:00Z")
        self.assertEqual(twin_scope1.run_scope, scope1)

        # Check Live scope is completely unaffected by either replay scope
        twin_live = self.app.get_twin_state(
            self.machine_id, session_token=self.session_token, run_scope="live"
        )
        self.assertIsNotNone(twin_live)
        self.assertEqual(twin_live.channels["rpm"].value, 1750.0)
        self.assertEqual(twin_live.channels["rpm"].observed_at, "2026-11-24T16:00:00Z")
        self.assertEqual(twin_live.run_scope, "live")

        # Check HTTP response is strictly live
        http_resp = self.http_client.get(
            f"/v1/machines/{self.machine_id}/twin",
            headers={"Authorization": f"Bearer {self.session_token}"},
        )
        self.assertEqual(http_resp.status_code, 200)
        self.assertEqual(http_resp.json()["channels"]["rpm"]["value"], 1750.0)

    def test_controlled_replay_fixture_rejects_live_scope(self) -> None:
        """The controlled replay fixture strictly rejects 'live' scope to prevent overwriting live state."""
        reading = ReplayReading(
            event_id="evt-rpm-invalid",
            source_id=self.source_id,
            channel="rpm",
            value=1800.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
        )

        with self.assertRaises(ValueError) as ctx:
            self.replay_fixture.replay_reading(reading, run_scope="live", credential=self.cred)
        self.assertIn("distinct from 'live'", str(ctx.exception))

        with self.assertRaises(ValueError):
            self.replay_fixture.replay_reading(reading, run_scope="LIVE", credential=self.cred)

        with self.assertRaises(ValueError):
            self.replay_fixture.replay_reading(reading, run_scope="", credential=self.cred)

    def test_replay_stream_across_all_four_channels(self) -> None:
        """Replay stream across all four telemetry channels updates only its replay scope."""
        # Live readings on all four channels
        self.app.ingest_reading(
            event_id="evt-live-rpm",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            credential=self.cred,
        )
        self.app.ingest_reading(
            event_id="evt-live-temp",
            source_id=self.source_id,
            channel="temperature",
            value=65.0,
            unit="°C",
            observed_at="2026-11-24T16:00:01Z",
            credential=self.cred,
        )
        self.app.ingest_reading(
            event_id="evt-live-vib",
            source_id=self.source_id,
            channel="vibration",
            value=2.8,
            unit="m/s²",
            observed_at="2026-11-24T16:00:02Z",
            credential=self.cred,
        )
        self.app.ingest_reading(
            event_id="evt-live-curr",
            source_id=self.source_id,
            channel="current",
            value=9.4,
            unit="A",
            observed_at="2026-11-24T16:00:03Z",
            credential=self.cred,
        )

        # Stream replay readings into scope 'replay-multichannel'
        replay_stream = [
            ReplayReading("evt-rep-rpm", self.source_id, "rpm", 1920.0, "RPM", "2026-11-24T16:15:00Z"),
            ReplayReading("evt-rep-temp", self.source_id, "temperature", 82.5, "°C", "2026-11-24T16:15:01Z"),
            ReplayReading("evt-rep-vib", self.source_id, "vibration", 4.6, "m/s²", "2026-11-24T16:15:02Z"),
            ReplayReading("evt-rep-curr", self.source_id, "current", 12.1, "A", "2026-11-24T16:15:03Z"),
        ]
        self.replay_fixture.replay_stream(
            readings=replay_stream,
            run_scope="replay-multichannel",
            credential=self.cred,
        )

        # Check live twin state: completely intact with original live readings
        live_twin = self.app.get_twin_state(self.machine_id, session_token=self.session_token)
        self.assertEqual(live_twin.channels["rpm"].value, 1750.0)
        self.assertEqual(live_twin.channels["temperature"].value, 65.0)
        self.assertEqual(live_twin.channels["vibration"].value, 2.8)
        self.assertEqual(live_twin.channels["current"].value, 9.4)

        # Check replay twin state: reflects the four replay readings
        rep_twin = self.app.get_twin_state(
            self.machine_id, session_token=self.session_token, run_scope="replay-multichannel"
        )
        self.assertEqual(rep_twin.channels["rpm"].value, 1920.0)
        self.assertEqual(rep_twin.channels["temperature"].value, 82.5)
        self.assertEqual(rep_twin.channels["vibration"].value, 4.6)
        self.assertEqual(rep_twin.channels["current"].value, 12.1)

    def test_deduplication_scoped_by_run_scope(self) -> None:
        """Deduplication key is (source_id, run_scope, event_id): same event_id in different scopes are distinct."""
        # Scope 1 ingest
        obs1 = self.app.ingest_reading(
            event_id="evt-shared-01",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            run_scope="replay-scope-a",
            credential=self.cred,
        )
        self.assertEqual(obs1.run_scope, "replay-scope-a")

        # Identical retry in Scope 1 returns original observation
        obs1_retry = self.app.ingest_reading(
            event_id="evt-shared-01",
            source_id=self.source_id,
            channel="rpm",
            value=1750.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            run_scope="replay-scope-a",
            credential=self.cred,
        )
        self.assertEqual(obs1_retry.event_id, "evt-shared-01")

        # Same event_id in Scope 2 with different value is completely independent
        obs2 = self.app.ingest_reading(
            event_id="evt-shared-01",
            source_id=self.source_id,
            channel="rpm",
            value=1850.0,
            unit="RPM",
            observed_at="2026-11-24T16:00:00Z",
            run_scope="replay-scope-b",
            credential=self.cred,
        )
        self.assertEqual(obs2.run_scope, "replay-scope-b")
        self.assertEqual(obs2.value, 1850.0)


if __name__ == "__main__":
    unittest.main()
