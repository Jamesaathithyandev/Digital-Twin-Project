# Physical Motor Telemetry Gateway (`hardware/motor_gateway`)

Implements the software gateway adapter and `POST /v1/telemetry` ingestion contract specified in **CDT-DOC-014 §4**.

## Verified Software Capabilities (Labelled Hardware-Contract Fixtures)
- **Telemetry Contract (`HW-02`, `HW-03`)**: Translates versioned `RawSensorFrame` readings (`°C`, `RPM`, `A`, `m/s²`) into authenticated `POST /v1/telemetry` requests, preserving valid stopped zeros (`0.0 RPM`, `0.0 A`) while flagging `missing`, `clipped`, and `sensor_fault` frames.
- **Disconnect Buffering & Retry Deduplication (`HW-04`)**: Holds unread frames in a bounded ring buffer with overflow tracking (`dropped_overflow_count`), retries stably with persistent `event_id` across reconnects, and deduplicates cleanly on the server.
- **Provenance & Tenant Isolation (`HW-05`)**: Bound `physical` sources preserve `provenance="physical"` separately from `"simulated"` and `"replay"` histories; wrong-machine or cross-tenant writes return generic `403 Ingestion access denied`.
- **Capability Disclosure (`HW-07`)**: Aggregate vibration profiles omit `bearing_spectral_feature`, triggering CVFKS D2 withholding rather than assuming unmeasured spectral data.

## Physical Pilot Blocker Status & Three-Tier Verification (CDT-DOC-014 §§5–7)

Verification is strictly separated across three levels:
1. **ESP32 Firmware Compilation (Verified)**: `hardware/esp32_firmware` compiles cleanly via `pio run` (`espressif32@6.9.0`, `esp32dev`, Arduino framework, `PubSubClient@^2.8`, `ArduinoJson@^7.2.1`) into `firmware.elf` and `firmware.bin` (RAM 16.0%, Flash 59.7%), implementing temperature/vibration/pressure/current/RPM framing, `quality` flags, NTP timestamps, credential fields, and bounded ring-buffer disconnect recovery.
2. **Local Mosquitto MQTT Broker Integration (Verified)**: `tests/test_mqtt_broker_integration.py` starts a real local `mosquitto` broker (`2.0.22`) in WSL, streams versioned MQTT payloads via `hardware/mqtt_publisher_fixture.py`, enforces per-device source authentication, deduplicates identical event IDs, routes valid messages through `MqttTelemetryBridge` -> `POST /v1/telemetry`, and isolates `sensor_fault` / malformed packets into `telemetry_quality_issues` without overwriting valid twins.
3. **Physical Energized Sensor Measurements (Pending Hardware Rig — `PENDING_HARDWARE_RIG`)**: Physical rig assembly (`HW-01`), live energized sensor calibration, and final physical sign-off (`HW-08`) remain **blocked/pending** in this software-only workspace until:
   - Procurement and delivery of motor, driver, ESP32 controller, transducer array, and protective guards (§6).
   - Supervisor pre-energization safety review and independent local emergency stop verification (`HW-01`).
   - Rest/nominal physical reference calibration records (`§5`, `HW-08`).

The [blank physical trial log](physical_trial_log.csv) captures one channel/reference comparison per row. Record the instrument, tolerance and approved setup identifier for each run. Link the raw trace and the lab’s sign-off from the completed record.
