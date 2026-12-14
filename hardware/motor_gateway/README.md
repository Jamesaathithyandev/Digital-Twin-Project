# Physical Motor Telemetry Gateway (`hardware/motor_gateway`)

Implements the software gateway adapter and `POST /v1/telemetry` ingestion contract specified in **CDT-DOC-014 §4**.

## Verified Software Capabilities (Labelled Hardware-Contract Fixtures)
- **Telemetry Contract (`HW-02`, `HW-03`)**: Translates versioned `RawSensorFrame` readings (`°C`, `RPM`, `A`, `m/s²`) into authenticated `POST /v1/telemetry` requests, preserving valid stopped zeros (`0.0 RPM`, `0.0 A`) while flagging `missing`, `clipped`, and `sensor_fault` frames.
- **Disconnect Buffering & Retry Deduplication (`HW-04`)**: Holds unread frames in a bounded ring buffer with overflow tracking (`dropped_overflow_count`), retries stably with persistent `event_id` across reconnects, and deduplicates cleanly on the server.
- **Provenance & Tenant Isolation (`HW-05`)**: Bound `physical` sources preserve `provenance="physical"` separately from `"simulated"` and `"replay"` histories; wrong-machine or cross-tenant writes return generic `403 Ingestion access denied`.
- **Capability Disclosure (`HW-07`)**: Aggregate vibration profiles omit `bearing_spectral_feature`, triggering CVFKS D2 withholding rather than assuming unmeasured spectral data.

## Physical Pilot Blocker Status (CDT-DOC-014 §§5–7)
Physical rig assembly (`HW-01`), live energized sensor calibration, and final physical sign-off (`HW-08`) are **blocked** in this software-only environment pending:
1. Procurement approval and physical delivery of motor, driver, controller, sensors, and protective guard fixtures (§6).
2. Supervisor pre-energization safety review and independent local emergency stop verification (`HW-01`).
3. Rest/nominal physical reference calibration records (`§5`, `HW-08`).
