"""Local development and verification HTTP server for Digital Twin platform.

CDT Stages 03–07 (Document 007 §5 & Document 032):
Runs a standard library WSGI server on 127.0.0.1:8000 (default 8000, or port via arg) with seeded test data:
- Authorized machine: machine-lathe-01 (4 live telemetry channels + System C overheating & vibration investigations)
- Standby machine: machine-new-standby (awaiting_data on all 4 channels)
- Foreign machine: machine-foreign-02 (owned by foreign organization org_foreign_corp)
- Valid session tokens:
  - token-admin-motorcorp (admin-01, organization_admin + engineer + publisher capabilities)
  - token-viewer-motorcorp (viewer-01, read-only member without engineer capability)
  - token-admin-foreign (admin-02, Foreign Corp)
  - token-admin-empty (admin-03, Empty Corp)
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server

from digital_twin.app.api import DigitalTwinHttpApp
from digital_twin.app.wiring import DigitalTwinApp
from digital_twin.features.anomaly_detection.baselines import CandidateWindowRecord
from digital_twin.features.anomaly_detection.features import TemperatureWindowSummary
from digital_twin.features.assets.service import FactoryZone
from digital_twin.features.identity.service import Session
from digital_twin.features.twins.api import SanitizedWSGIRequestHandler


class ThreadedWSGIServer(ThreadingMixIn, WSGIServer):
    """Multi-threaded WSGI server handling concurrent and keep-alive HTTP requests."""

    daemon_threads = True


def _seed_fixed_session(
    app: DigitalTwinApp,
    user_id: str,
    email: str,
    display_name: str,
    token: str,
    now: datetime,
) -> None:
    session = Session(
        user_id=user_id,
        email=email,
        display_name=display_name,
        is_active=True,
        session_token=token,
        created_at=now,
        expires_at=now + timedelta(days=7),
    )
    app.identity._repo.save_session(session)


def seed_demo_data(app: DigitalTwinApp) -> None:
    """Populate clean organizations, machines, baselines, telemetry, and Stage 07 investigations."""
    now = datetime.now(timezone.utc)

    # 1. Organization 1 setup (Motor Corp)
    org1_id = "org_motor_corp"
    app.register_organization(org1_id, "Motor Corp")

    app.register_user("admin-01", "admin1@motorcorp.com", "Admin MotorCorp")
    app.set_user_credentials("admin-01", "admin-pass-01")
    app.add_user_to_organization(
        "admin-01",
        org1_id,
        role="organization_admin",
        capabilities=("engineer", "publisher"),
    )

    token1 = "token-admin-motorcorp"
    _seed_fixed_session(app, "admin-01", "admin1@motorcorp.com", "Admin MotorCorp", token1, now)

    app.register_user("viewer-01", "viewer1@motorcorp.com", "Observer MotorCorp")
    app.set_user_credentials("viewer-01", "viewer-pass-01")
    app.add_user_to_organization(
        "viewer-01", org1_id, role="member", capabilities=("inspect_machine",)
    )
    _seed_fixed_session(
        app,
        "viewer-01",
        "viewer1@motorcorp.com",
        "Observer MotorCorp",
        "token-viewer-motorcorp",
        now,
    )

    # 2. Register Machine 1 (Authorized motor with 4 live telemetry channels)
    machine1_id = "machine-lathe-01"
    app.register_machine(machine1_id, org1_id, "Lathe Motor #1", session_token=token1)

    source1_id = "sensor-sim-01"
    cred1 = "cred-secret-01"
    app.bind_source(
        source_id=source1_id,
        machine_id=machine1_id,
        source_type="simulated",
        permitted_channels=("rpm", "temperature", "vibration", "current"),
        session_token=token1,
        credential=cred1,
    )

    # Register machining factory and CNC twin layout before scoped lathe manual seeding
    f_mach = app.register_factory(
        factory_id="factory-machining-north",
        tenant_id=org1_id,
        display_name="North Precision Machining Plant",
        plant_type="machining",
        description="High-speed CNC turning, standby spindle reserve, robotic handling, and pallet transfer.",
        floor_columns=12,
        floor_rows=8,
        zones=(
            FactoryZone("zone-spindle", "Zone A · Spindle Bay", "machining", 0.6, 0.8, 4.6, 3.2),
            FactoryZone("zone-robotics", "Zone B · Robotic Handling", "automation", 6.0, 0.8, 4.8, 3.2),
            FactoryZone("zone-conveyor", "Zone C · Transfer Conveyor", "logistics", 0.8, 4.8, 10.0, 2.4),
        ),
        session_token=token1,
    )
    app.register_floor_equipment(
        "eq-cnc-lathe-01",
        f_mach.factory_id,
        "CNC Lathe #1 (Spindle Twin)",
        "cnc_lathe",
        "zone-spindle",
        pos_x=2.1,
        pos_y=2.2,
        twin_machine_id=machine1_id,
        twin_role_note=(
            "CNC Lathe enclosure representing connected spindle drive motor twin (machine-lathe-01). "
            "Live RPM, temperature, vibration, supply current, trend charts, and investigations come from this twin."
        ),
        is_illustrative=False,
        session_token=token1,
    )

    # Seed approved healthy baseline & approved maintenance manual for Stage 07 investigation
    base_windows = []
    for idx, med in enumerate((62.4, 63.0, 63.6), 1):
        base_windows.append(
            CandidateWindowRecord(
                window_id=f"w-seed-{idx}",
                episode_id=f"e-seed-{idx}",
                machine_id=machine1_id,
                operating_regime="nominal",
                channel="temperature",
                profile_version="1.0.0",
                health_status="healthy",
                review_status="reviewed",
                summary=TemperatureWindowSummary(
                    status="sufficient",
                    machine_id=machine1_id,
                    run_scope=f"replay-seed-fit-{idx}",
                    channel="temperature",
                    window_bounds=(f"2026-12-01T10:0{idx}:00Z", f"2026-12-01T10:0{idx}:10Z"),
                    expected_slot_count=10,
                    valid_slot_count=10,
                    coverage=1.0,
                    median_celsius=med,
                    selected_readings_count=10,
                ),
            )
        )
    app.fit_temperature_baseline_candidate(
        windows=base_windows,
        machine_id=machine1_id,
        operating_regime="nominal",
        baseline_id="BASE-LATHE-01",
        version="1.0.0",
        session_token=token1,
        save=True,
    )
    app.review_baseline_candidate(
        baseline_id="BASE-LATHE-01",
        version="1.0.0",
        decision="approved",
        rationale="Approved nominal lathe temperature baseline for Stage 07 verification",
        session_token=token1,
    )
    app.activate_baseline("BASE-LATHE-01", "1.0.0", session_token=token1)

    doc_rev = app.register_document_revision(
        document_id="doc-lathe-manual",
        tenant_id=org1_id,
        title="CNC Lathe Main Motor Maintenance Manual",
        revision="1.0",
        revision_id="rev-lathe-manual-1",
        approve=False,
        applicable_factory_ids=("factory-machining-north",),
        applicable_machine_ids=(machine1_id,),
        session_token=token1,
    )
    app.add_document_passage(
        revision_id=doc_rev.revision_id,
        heading="Cooling Shroud and Thermal Protection",
        section_locator="§4.2",
        text=(
            "Sustained motor housing overheating above 70 C under nominal supply current and stable RPM "
            "indicates obstructed cooling shroud intake louvers or fan airflow restriction."
        ),
        channel_tags=("temperature",),
        passage_id="pas-cooling-01",
        session_token=token1,
    )
    app.approve_document_revision(doc_rev.revision_id, session_token=token1)

    # Seed approved Historical Incident Report & Maintenance Log so all 4 diagram document types exist in library
    inc_rev = app.register_document_revision(
        document_id="doc-lathe-incident-2026",
        tenant_id=org1_id,
        title="Historical Incident Report · Spindle Cooling Airflow Restriction",
        source_type="incident_report",
        revision="1.0",
        revision_id="rev-lathe-inc-1",
        approve=False,
        applicable_factory_ids=("factory-machining-north",),
        applicable_machine_ids=(machine1_id,),
        session_token=token1,
    )
    app.add_document_passage(
        revision_id=inc_rev.revision_id,
        heading="Incident Summary · Coolant Louver Lint Clog",
        section_locator="Incident #INC-2026-09",
        text=(
            "Operator observed gradual spindle housing rise to 78 C over 12 minutes while supply current stayed at 9.4 A. "
            "Clearing cooling intake mesh restored nominal 64 C operating temperature within 6 minutes."
        ),
        channel_tags=("temperature", "rpm"),
        passage_id="pas-inc-cooling-01",
        session_token=token1,
    )
    app.approve_document_revision(inc_rev.revision_id, session_token=token1)

    # Seed historical overheating episode BEFORE current live snapshot (preserves Stage 03 live twin values)
    hist_start = now - timedelta(minutes=30)
    for sec in range(9):
        ts_obs = (hist_start + timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%SZ")
        app.ingest_reading(
            event_id=f"evt-seed-hot-{sec}",
            source_id=source1_id,
            channel="temperature",
            value=75.8 + sec * 0.2,
            unit="°C",
            observed_at=ts_obs,
            credential=cred1,
        )
    hist_cutoff = datetime.now(timezone.utc) + timedelta(milliseconds=10)
    hot_win = app.build_evidence_window(
        machine_id=machine1_id,
        start_time=hist_start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        end_time=(hist_start + timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        cutoff_time=hist_cutoff.isoformat(),
        run_scope="live",
        channel="temperature",
        session_token=token1,
    )
    app.create_investigation_job(
        window=hot_win,
        session_token=token1,
        idempotency_key="seed-overheat-job-01",
        baseline_id="BASE-LATHE-01",
        baseline_version="1.0.0",
        variant="C",
        job_id="job-seed-overheat-01",
    )

    # Seed earlier aggregate vibration episode (missing spectral feature -> high uncertainty example)
    vib_start = now - timedelta(minutes=45)
    for sec in range(6):
        ts_obs = (vib_start + timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%SZ")
        app.ingest_reading(
            event_id=f"evt-seed-vib-{sec}",
            source_id=source1_id,
            channel="vibration",
            value=6.8,
            unit="m/s²",
            observed_at=ts_obs,
            credential=cred1,
        )
    vib_cutoff = datetime.now(timezone.utc) + timedelta(milliseconds=10)
    vib_win = app.build_evidence_window(
        machine_id=machine1_id,
        start_time=vib_start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        end_time=(vib_start + timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        cutoff_time=vib_cutoff.isoformat(),
        run_scope="live",
        channel="vibration",
        session_token=token1,
    )
    app.create_investigation_job(
        window=vib_win,
        session_token=token1,
        idempotency_key="seed-vibration-job-02",
        variant="C",
        job_id="job-seed-vib-02",
    )

    worker = app.create_investigation_worker(worker_id="seed-worker-01")
    while worker.run_next().status != "idle":
        pass

    # Ingest historical trend points + final Stage 03 live snapshot AFTER investigation windows
    for idx in range(1, 7):
        ts_hist = (now - timedelta(minutes=14 - idx * 2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        app.ingest_reading(
            event_id=f"evt-hist-rpm-{idx}",
            source_id=source1_id,
            channel="rpm",
            value=1736.0 + idx * 2.0,
            unit="RPM",
            observed_at=ts_hist,
            credential=cred1,
        )
        app.ingest_reading(
            event_id=f"evt-hist-temp-{idx}",
            source_id=source1_id,
            channel="temperature",
            value=63.2 + idx * 0.25,
            unit="°C",
            observed_at=ts_hist,
            credential=cred1,
        )
        app.ingest_reading(
            event_id=f"evt-hist-vib-{idx}",
            source_id=source1_id,
            channel="vibration",
            value=2.45 + idx * 0.05,
            unit="m/s²",
            observed_at=ts_hist,
            credential=cred1,
        )
        app.ingest_reading(
            event_id=f"evt-hist-curr-{idx}",
            source_id=source1_id,
            channel="current",
            value=9.05 + idx * 0.05,
            unit="A",
            observed_at=ts_hist,
            credential=cred1,
        )

    iso_now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    app.ingest_reading(
        event_id="evt-rpm-01",
        source_id=source1_id,
        channel="rpm",
        value=1750.0,
        unit="RPM",
        observed_at=iso_now,
        credential=cred1,
    )
    app.ingest_reading(
        event_id="evt-temp-01",
        source_id=source1_id,
        channel="temperature",
        value=65.0,
        unit="°C",
        observed_at=iso_now,
        credential=cred1,
    )
    app.ingest_reading(
        event_id="evt-vib-01",
        source_id=source1_id,
        channel="vibration",
        value=2.8,
        unit="m/s²",
        observed_at=iso_now,
        credential=cred1,
    )
    app.ingest_reading(
        event_id="evt-curr-01",
        source_id=source1_id,
        channel="current",
        value=9.4,
        unit="A",
        observed_at=iso_now,
        credential=cred1,
    )

    # 3. Register Machine 2 (Standby machine: registered but awaiting data)
    machine_standby_id = "machine-new-standby"
    app.register_machine(machine_standby_id, org1_id, "Standby Motor #2", session_token=token1)
    app.bind_source(
        source_id="sensor-sim-02",
        machine_id=machine_standby_id,
        source_type="simulated",
        permitted_channels=("rpm", "temperature", "vibration", "current"),
        session_token=token1,
        credential="cred-secret-02",
    )

    # 3b. Register Utilities Plant connected twins (pump with 3 channels + stale compressor with 4 channels)
    machine_pump_id = "machine-pump-drive-01"
    app.register_machine(machine_pump_id, org1_id, "Coolant Pump Motor #1", session_token=token1)
    app.bind_source(
        source_id="sensor-pump-01",
        machine_id=machine_pump_id,
        source_type="simulated",
        permitted_channels=("rpm", "temperature", "vibration"),
        session_token=token1,
        credential="cred-pump-01",
    )
    for idx in range(1, 8):
        ts_pump = (now - timedelta(minutes=8 - idx)).strftime("%Y-%m-%dT%H:%M:%SZ")
        app.ingest_reading(
            event_id=f"evt-pump-rpm-{idx}",
            source_id="sensor-pump-01",
            channel="rpm",
            value=2880.0 + idx * 5.0,
            unit="RPM",
            observed_at=ts_pump,
            credential="cred-pump-01",
        )
        app.ingest_reading(
            event_id=f"evt-pump-temp-{idx}",
            source_id="sensor-pump-01",
            channel="temperature",
            value=66.5 + idx * 0.4,
            unit="°C",
            observed_at=ts_pump,
            credential="cred-pump-01",
        )
        app.ingest_reading(
            event_id=f"evt-pump-vib-{idx}",
            source_id="sensor-pump-01",
            channel="vibration",
            value=3.4 + idx * 0.08,
            unit="m/s²",
            observed_at=ts_pump,
            credential="cred-pump-01",
        )
    pump_now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    app.ingest_reading(
        event_id="evt-pump-rpm-now",
        source_id="sensor-pump-01",
        channel="rpm",
        value=2920.0,
        unit="RPM",
        observed_at=pump_now,
        credential="cred-pump-01",
    )
    app.ingest_reading(
        event_id="evt-pump-temp-now",
        source_id="sensor-pump-01",
        channel="temperature",
        value=69.6,
        unit="°C",
        observed_at=pump_now,
        credential="cred-pump-01",
    )
    app.ingest_reading(
        event_id="evt-pump-vib-now",
        source_id="sensor-pump-01",
        channel="vibration",
        value=4.1,
        unit="m/s²",
        observed_at=pump_now,
        credential="cred-pump-01",
    )

    machine_comp_id = "machine-compressor-02"
    app.register_machine(machine_comp_id, org1_id, "Air Compressor Motor #2", session_token=token1)
    app.bind_source(
        source_id="sensor-comp-02",
        machine_id=machine_comp_id,
        source_type="simulated",
        permitted_channels=("rpm", "temperature", "vibration", "current", "pressure"),
        session_token=token1,
        credential="cred-comp-02",
    )
    for idx in range(1, 8):
        ts_comp = (now - timedelta(minutes=16 - idx * 2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        app.ingest_reading(
            event_id=f"evt-comp-rpm-{idx}",
            source_id="sensor-comp-02",
            channel="rpm",
            value=1460.0 + idx * 2.5,
            unit="RPM",
            observed_at=ts_comp,
            credential="cred-comp-02",
        )
        app.ingest_reading(
            event_id=f"evt-comp-temp-{idx}",
            source_id="sensor-comp-02",
            channel="temperature",
            value=70.2 + idx * 0.45,
            unit="°C",
            observed_at=ts_comp,
            credential="cred-comp-02",
        )
        app.ingest_reading(
            event_id=f"evt-comp-vib-{idx}",
            source_id="sensor-comp-02",
            channel="vibration",
            value=4.4 + idx * 0.1,
            unit="m/s²",
            observed_at=ts_comp,
            credential="cred-comp-02",
        )
        app.ingest_reading(
            event_id=f"evt-comp-curr-{idx}",
            source_id="sensor-comp-02",
            channel="current",
            value=11.1 + idx * 0.1,
            unit="A",
            observed_at=ts_comp,
            credential="cred-comp-02",
        )
        app.ingest_reading(
            event_id=f"evt-comp-press-{idx}",
            source_id="sensor-comp-02",
            channel="pressure",
            value=6.4 + idx * 0.09,
            unit="bar",
            observed_at=ts_comp,
            credential="cred-comp-02",
        )
    # Last compressor sample intentionally > 3s old so it genuinely exhibits 'stale' telemetry
    comp_stale = (now - timedelta(seconds=18)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for ch, val, unit in (
        ("rpm", 1480.0, "RPM"),
        ("temperature", 73.5, "°C"),
        ("vibration", 5.2, "m/s²"),
        ("current", 11.8, "A"),
        ("pressure", 7.1, "bar"),
    ):
        app.ingest_reading(
            event_id=f"evt-comp-{ch}-last",
            source_id="sensor-comp-02",
            channel=ch,
            value=val,
            unit=unit,
            observed_at=comp_stale,
            credential="cred-comp-02",
        )

    # 3c-phys. Physical MQTT-ready ESP32 bench rig (awaiting hardware/MQTT frames initially)
    machine_esp_id = "machine-esp32-bench-01"
    app.register_machine(machine_esp_id, org1_id, "ESP32 Bench Motor #1", session_token=token1)
    app.bind_source(
        source_id="esp32-bench-01",
        machine_id=machine_esp_id,
        source_type="physical",
        permitted_channels=("temperature", "vibration", "pressure", "current", "rpm"),
        session_token=token1,
        credential="cred-esp32-bench-01",
    )

    # 3c. Seed remaining Multi-Factory Demo Floor Layouts for Motor Corp
    app.register_floor_equipment(
        "eq-spindle-standby-02",
        f_mach.factory_id,
        "Standby Spindle Motor #2",
        "motor",
        "zone-spindle",
        pos_x=4.1,
        pos_y=2.2,
        twin_machine_id=machine_standby_id,
        twin_role_note=(
            "Connected standby motor twin (machine-new-standby) currently awaiting live telemetry packets."
        ),
        is_illustrative=False,
        session_token=token1,
    )
    app.register_floor_equipment(
        "eq-robot-mach-01",
        f_mach.factory_id,
        "Gantry Loading Robot R-1",
        "robot_cell",
        "zone-robotics",
        pos_x=7.5,
        pos_y=2.2,
        twin_role_note=(
            "Illustrative factory-floor visual for robotic cell R-1. No telemetry source or digital twin is connected."
        ),
        is_illustrative=True,
        session_token=token1,
    )
    app.register_floor_equipment(
        "eq-cnc-lathe-03",
        f_mach.factory_id,
        "CNC Cell #2 (Floor Layout)",
        "cnc_lathe",
        "zone-robotics",
        pos_x=9.5,
        pos_y=2.2,
        twin_role_note=(
            "Illustrative secondary CNC enclosure visual for layout orientation. No sensor or digital twin is connected."
        ),
        is_illustrative=True,
        session_token=token1,
    )
    app.register_floor_equipment(
        "eq-conveyor-mach-01",
        f_mach.factory_id,
        "Main Pallet Conveyor C-1",
        "conveyor",
        "zone-conveyor",
        pos_x=5.6,
        pos_y=5.9,
        twin_role_note=(
            "Illustrative production transfer conveyor line across Zone C. No telemetry source or digital twin is connected."
        ),
        is_illustrative=True,
        session_token=token1,
    )
    app.register_floor_equipment(
        "eq-esp32-bench-01",
        f_mach.factory_id,
        "ESP32 Bench Motor #1 (MQTT)",
        "motor",
        "zone-spindle",
        pos_x=1.6,
        pos_y=5.6,
        twin_machine_id=machine_esp_id,
        twin_role_note=(
            "Physical-provenance ESP32/MQTT bench twin (esp32-bench-01) supporting temperature, vibration, pressure, current, and RPM. Awaiting real physical rig or local MQTT fixture."
        ),
        is_illustrative=False,
        session_token=token1,
    )

    f_util = app.register_factory(
        factory_id="factory-utilities-west",
        tenant_id=org1_id,
        display_name="West Utilities & Compression Plant",
        plant_type="utilities",
        description="Coolant circulation pump skid, plant air compressor bay, and overhead utility distribution.",
        floor_columns=12,
        floor_rows=8,
        zones=(
            FactoryZone("zone-pumps", "Zone A · Coolant Pump Skid", "hydraulics", 0.6, 0.8, 4.6, 3.3),
            FactoryZone("zone-compression", "Zone B · Air Compression Bay", "compression", 6.0, 0.8, 5.2, 3.3),
            FactoryZone("zone-header", "Zone C · Utility Distribution Line", "distribution", 1.0, 4.8, 9.6, 2.4),
        ),
        session_token=token1,
    )
    app.register_floor_equipment(
        "eq-pump-drive-01",
        f_util.factory_id,
        "Coolant Pump Drive #1",
        "pump",
        "zone-pumps",
        pos_x=2.2,
        pos_y=2.3,
        twin_machine_id=machine_pump_id,
        twin_role_note=(
            "Pump skid model representing connected coolant pump motor twin (machine-pump-drive-01). "
            "Supply current sensing is not supported on this feeder."
        ),
        is_illustrative=False,
        session_token=token1,
    )
    app.register_floor_equipment(
        "eq-pump-motor-aux",
        f_util.factory_id,
        "Standby Booster Motor M-01",
        "motor",
        "zone-pumps",
        pos_x=4.1,
        pos_y=2.3,
        twin_role_note=(
            "Illustrative standby booster motor on the pump skid. No telemetry source or digital twin is connected."
        ),
        is_illustrative=True,
        session_token=token1,
    )
    app.register_floor_equipment(
        "eq-compressor-02",
        f_util.factory_id,
        "Plant Air Compressor #2",
        "compressor",
        "zone-compression",
        pos_x=8.4,
        pos_y=2.3,
        twin_machine_id=machine_comp_id,
        twin_role_note=(
            "Rotary air compressor representing connected drive twin (machine-compressor-02) with stale-sample age visibility."
        ),
        is_illustrative=False,
        session_token=token1,
    )
    app.register_floor_equipment(
        "eq-utility-conveyor-01",
        f_util.factory_id,
        "Coolant Return Header Line",
        "conveyor",
        "zone-header",
        pos_x=5.6,
        pos_y=5.9,
        twin_role_note=(
            "Illustrative utility header run serving the plant bay. No telemetry source or digital twin is connected."
        ),
        is_illustrative=True,
        session_token=token1,
    )

    log_rev = app.register_document_revision(
        document_id="doc-comp-maint-log",
        tenant_id=org1_id,
        title="Maintenance Log · Compressor #2 Pressure & Seal Check",
        source_type="maintenance_log",
        revision="1.0",
        revision_id="rev-comp-log-1",
        approve=False,
        applicable_factory_ids=("factory-utilities-west",),
        applicable_machine_ids=(machine_comp_id,),
        session_token=token1,
    )
    app.add_document_passage(
        revision_id=log_rev.revision_id,
        heading="Manifold Pressure & Discharge Inspection",
        section_locator="Log Entry #2026-11",
        text=(
            "Baseline air discharge pressure measured 6.8 to 7.1 bar under nominal 1480 RPM speed. "
            "Drop below 6.0 bar or elevated vibration above 6.0 m/s^2 warrants unloader valve and bearing inspection."
        ),
        channel_tags=("pressure", "vibration"),
        passage_id="pas-comp-log-01",
        session_token=token1,
    )
    app.approve_document_revision(log_rev.revision_id, session_token=token1)

    # 4. Organization 2 setup (Foreign Corp)
    org2_id = "org_foreign_corp"
    app.register_organization(org2_id, "Foreign Corp")

    app.register_user("admin-02", "admin2@foreigncorp.com", "Admin ForeignCorp")
    app.set_user_credentials("admin-02", "admin-pass-02")
    app.add_user_to_organization(
        "admin-02",
        org2_id,
        role="organization_admin",
        capabilities=("engineer", "publisher"),
    )

    token2 = "token-admin-foreign"
    _seed_fixed_session(app, "admin-02", "admin2@foreigncorp.com", "Admin ForeignCorp", token2, now)

    machine2_id = "machine-foreign-02"
    app.register_machine(machine2_id, org2_id, "Press Motor #2", session_token=token2)
    f_foreign = app.register_factory(
        factory_id="factory-foreign-press",
        tenant_id=org2_id,
        display_name="Foreign Press Plant",
        plant_type="press_shop",
        description="Stamping and hydraulic press bay.",
        floor_columns=10,
        floor_rows=6,
        zones=(FactoryZone("zone-press", "Zone A · Heavy Press Row", "machining", 1.0, 1.0, 6.0, 3.5),),
        session_token=token2,
    )
    app.register_floor_equipment(
        "eq-foreign-press-02",
        f_foreign.factory_id,
        "Press Motor #2",
        "motor",
        "zone-press",
        pos_x=3.5,
        pos_y=2.6,
        twin_machine_id=machine2_id,
        twin_role_note="Connected press motor twin (machine-foreign-02), awaiting telemetry packets.",
        is_illustrative=False,
        session_token=token2,
    )
    app.bind_source(
        source_id="sensor-foreign-02",
        machine_id=machine2_id,
        source_type="simulated",
        permitted_channels=("rpm", "temperature", "vibration", "current"),
        session_token=token2,
        credential="cred-foreign-02",
    )
    _seed_foreign_partner_exchange_examples(app, now, token2)

    # 5. Organization 3 setup (Empty Corp with 0 machines)
    org3_id = "org_empty_corp"
    app.register_organization(org3_id, "Empty Corp")

    app.register_user("admin-03", "admin3@emptycorp.com", "Admin EmptyCorp")
    app.set_user_credentials("admin-03", "admin-pass-03")
    app.add_user_to_organization("admin-03", org3_id, role="organization_admin")

    token3 = "token-admin-empty"
    _seed_fixed_session(app, "admin-03", "admin3@emptycorp.com", "Admin EmptyCorp", token3, now)


def _seed_foreign_partner_exchange_examples(
    app: DigitalTwinApp, now: datetime, token2: str
) -> None:
    """Idempotently seed two Foreign Corp partner shared cases for CVFKS helped vs withheld showcase."""
    org2_id = "org_foreign_corp"
    machine2_id = "machine-foreign-02"
    if app.assets.get_machine(machine2_id) is None or app.exchange._repo.list_cases(
        owner_tenant_id=org2_id
    ):
        return
    if app.assets.get_binding("sensor-foreign-02") is None:
        app.bind_source(
            "sensor-foreign-02",
            machine_id=machine2_id,
            source_type="simulated",
            permitted_channels=("rpm", "temperature", "vibration", "current"),
            session_token=token2,
            credential="cred-foreign-02",
        )
    cutoff_iso = (now + timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fc_t0 = now - timedelta(days=3)
    for idx_fc in range(6):
        ts_fc = (fc_t0 + timedelta(seconds=idx_fc)).strftime("%Y-%m-%dT%H:%M:%SZ")
        app.ingest_reading(
            event_id=f"evt-fc-heat-{idx_fc}",
            source_id="sensor-foreign-02",
            channel="temperature",
            value=79.0 + idx_fc * 0.3,
            unit="°C",
            observed_at=ts_fc,
            run_scope="fc-hist-heat",
            credential="cred-foreign-02",
        )
    fc_w_heat = app.build_evidence_window(
        machine_id=machine2_id,
        start_time=fc_t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
        end_time=(fc_t0 + timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        cutoff_time=cutoff_iso,
        run_scope="fc-hist-heat",
        channel="temperature",
        session_token=token2,
    )
    fc_job_heat = app.create_investigation_job(
        window=fc_w_heat,
        session_token=token2,
        idempotency_key="seed-fc-heat-job-01",
        variant="C",
        job_id="job-seed-fc-heat-01",
    )
    app.create_investigation_worker().run_next(tenant_id=org2_id, job_id=fc_job_heat.job_id)
    app.submit_investigation_review(
        fc_job_heat.job_id,
        decision="corrected",
        corrected_cause="overheating",
        rationale="Cooling air intake lint blockage cleared after housing overheating.",
        fault_signature="Sustained stator housing temperature above 79 C at nominal speed",
        operating_regime="nominal",
        machine_category="induction_motor",
        component_inventory=("stator", "rotor", "bearing"),
        sensor_capabilities=("temperature", "vibration", "rpm"),
        observed_features=("temperature",),
        session_token=token2,
    )
    app.record_intervention_outcome(
        fc_job_heat.job_id,
        intervention_taken="Cleared intake cooling mesh and flushed shroud",
        observed_result="Housing temperature stabilized at 64.5 C",
        resolved_fault=True,
        session_token=token2,
    )
    fc_cases = app.list_validated_local_cases(session_token=token2) or []
    fc_heat_lc = next(c for c in fc_cases if c.source_incident_id == fc_job_heat.job_id)
    prev_fc_h = app.create_publication_preview(
        fc_heat_lc.case_id,
        version=fc_heat_lc.version,
        audience_scope="all_participants",
        override_critical_features=("temperature",),
        session_token=token2,
    )
    app.approve_and_publish_case(
        prev_fc_h.preview_id,
        expected_digest=prev_fc_h.preview_digest,
        source_alias="Plant Partner B",
        session_token=token2,
    )

    fc_t1 = now - timedelta(days=2)
    for idx_fc in range(6):
        ts_fc = (fc_t1 + timedelta(seconds=idx_fc)).strftime("%Y-%m-%dT%H:%M:%SZ")
        app.ingest_reading(
            event_id=f"evt-fc-vib-{idx_fc}",
            source_id="sensor-foreign-02",
            channel="vibration",
            value=7.4 + idx_fc * 0.1,
            unit="m/s²",
            observed_at=ts_fc,
            run_scope="fc-hist-vib",
            credential="cred-foreign-02",
        )
    fc_w_vib = app.build_evidence_window(
        machine_id=machine2_id,
        start_time=fc_t1.strftime("%Y-%m-%dT%H:%M:%SZ"),
        end_time=(fc_t1 + timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        cutoff_time=cutoff_iso,
        run_scope="fc-hist-vib",
        channel="vibration",
        session_token=token2,
    )
    fc_job_vib = app.create_investigation_job(
        window=fc_w_vib,
        session_token=token2,
        idempotency_key="seed-fc-vib-job-02",
        variant="C",
        job_id="job-seed-fc-vib-02",
    )
    app.create_investigation_worker().run_next(tenant_id=org2_id, job_id=fc_job_vib.job_id)
    app.submit_investigation_review(
        fc_job_vib.job_id,
        decision="corrected",
        corrected_cause="bearing_degradation",
        rationale="Verified outer-race ball bearing spalling via high-frequency envelope spectrum.",
        fault_signature="Elevated radial vibration with 9.1 kHz outer-race spectral harmonic peak",
        operating_regime="nominal",
        machine_category="induction_motor",
        component_inventory=("stator", "rotor", "bearing"),
        sensor_capabilities=("vibration", "temperature", "rpm"),
        observed_features=("vibration", "bearing_spectral_feature"),
        session_token=token2,
    )
    app.record_intervention_outcome(
        fc_job_vib.job_id,
        intervention_taken="Replaced drive-end ball bearing",
        observed_result="Eliminated 9.1 kHz outer-race spectral harmonic",
        resolved_fault=True,
        session_token=token2,
    )
    fc_cases2 = app.list_validated_local_cases(session_token=token2) or []
    fc_vib_lc = next(c for c in fc_cases2 if c.source_incident_id == fc_job_vib.job_id)
    prev_fc_v = app.create_publication_preview(
        fc_vib_lc.case_id,
        version=fc_vib_lc.version,
        audience_scope="all_participants",
        override_critical_features=("vibration", "bearing_spectral_feature"),
        session_token=token2,
    )
    app.approve_and_publish_case(
        prev_fc_v.preview_id,
        expected_digest=prev_fc_v.preview_digest,
        source_alias="Heavy Stamping Partner",
        session_token=token2,
    )


def _refresh_demo_sessions(app: DigitalTwinApp) -> None:
    """Keep fixed demo session tokens valid across restarts without modifying persisted data."""
    now = datetime.now(timezone.utc)
    demo_tokens = (
        ("admin-01", "admin1@motorcorp.com", "Admin MotorCorp", "token-admin-motorcorp"),
        ("viewer-01", "viewer1@motorcorp.com", "Observer MotorCorp", "token-viewer-motorcorp"),
        ("admin-02", "admin2@foreigncorp.com", "Admin ForeignCorp", "token-admin-foreign"),
        ("admin-03", "admin3@emptycorp.com", "Admin EmptyCorp", "token-admin-empty"),
    )
    for uid, email, name, tok in demo_tokens:
        if app.identity._repo.get_user(uid) is not None:
            _seed_fixed_session(app, uid, email, name, tok, now)
    _seed_foreign_partner_exchange_examples(app, now, "token-admin-foreign")


def create_seeded_app(*, use_postgres: bool = False, database_url: str | None = None) -> DigitalTwinHttpApp:
    """Create and seed DigitalTwinApp instance (in-memory or PostgreSQL-backed) for local verification."""
    if use_postgres or os.environ.get("DIGITAL_TWIN_USE_POSTGRES") == "1":
        app = DigitalTwinApp.from_database_url(database_url, apply_schema=True)
        if app.identity.get_organization("org_motor_corp") is None:
            seed_demo_data(app)
        else:
            _refresh_demo_sessions(app)
        return DigitalTwinHttpApp(app)

    app = DigitalTwinApp()
    seed_demo_data(app)
    return DigitalTwinHttpApp(app)


def main() -> None:
    """Run local backend server on 127.0.0.1:8000."""
    if "--help" in sys.argv or "-h" in sys.argv:
        print("Usage: python -m digital_twin.run_local_server [--postgres] [--mqtt]")
        print("  --postgres  Persist state in DIGITAL_TWIN_DATABASE_URL (auto-applies migrations 001..011).")
        print("  --mqtt      Start local Mosquitto MQTT telemetry subscriber bridge (127.0.0.1:1883).")
        return
    use_pg = "--postgres" in sys.argv
    use_mqtt = "--mqtt" in sys.argv or os.environ.get("DIGITAL_TWIN_MQTT_ENABLED") == "1"
    http_app = create_seeded_app(use_postgres=use_pg)

    mqtt_bridge = None
    if use_mqtt:
        from digital_twin.features.telemetry.mqtt_ingestor import MqttTelemetryBridge

        broker_host = os.environ.get("DIGITAL_TWIN_MQTT_HOST", "127.0.0.1")
        broker_port = int(os.environ.get("DIGITAL_TWIN_MQTT_PORT", "1883"))
        mqtt_bridge = MqttTelemetryBridge(
            http_app.app, broker_host=broker_host, broker_port=broker_port
        )
        try:
            connected = mqtt_bridge.start(connect_timeout=3.0)
            print(
                f"MQTT subscriber {'connected' if connected else 'connecting'} at {broker_host}:{broker_port}",
                file=sys.stderr,
            )
        except Exception as exc:
            print(f"MQTT bridge startup warning ({broker_host}:{broker_port}): {exc}", file=sys.stderr)
            mqtt_bridge = None

    port = int(os.environ.get("DIGITAL_TWIN_PORT", "8000"))
    host = "127.0.0.1"
    server = make_server(
        host,
        port,
        http_app,
        server_class=ThreadedWSGIServer,
        handler_class=SanitizedWSGIRequestHandler,
    )
    print(f"Digital Twin HTTP Backend running at http://{host}:{port}/", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping backend server...", file=sys.stderr)
        if mqtt_bridge is not None:
            mqtt_bridge.stop()
        server.server_close()


if __name__ == "__main__":
    main()
