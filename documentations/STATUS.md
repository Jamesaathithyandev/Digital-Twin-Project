# Project status

**Updated** — 13 December 2026  
**Milestone** — Stage 06 complete (Checkpoints 06A–06C verified: Investigation Jobs, Worker Claiming/Timeouts, Local Knowledge Retrieval)

## Verified in this workspace

- Documents 001–032 and the original 0th Review PDF are present.
- The project has a root README, agent instructions and a Git ignore file.
- **Stage 01 verified with test-only in-memory storage:**
  - **Checkpoint 01A**: Workspace confirmed; Git 2.55.0 and Python 3.11.9 verified. Local PostgreSQL tooling uninstalled/inactive.
  - **Checkpoint 01B**: Minimal backend entry point (`digital_twin.app.main`) and repeatable fresh-process startup smoke test (`tests/test_startup.py`).
  - **Checkpoint 01C**: Machine registration, source binding, and ingestion of one simulated RPM observation reaching the current twin state (`tests/test_rpm_slice.py`).
  - **Checkpoint 01D**: Duplicate delivery handling per Document 008 §3.1. An identical retry returns the original observation and receipt timestamp, keeps one stored record in history, and skips duplicate projection (`tests/test_deduplication.py`).
  - **Checkpoint 01E**: Late delivery ordering and Stage 01 close. A late older observation enters telemetry history without replacing the newer twin state. Timestamp comparisons use parsed `datetime`. Equal observation times prefer earlier persisted receipt with deterministic event ID tie-breaking (`tests/test_late_delivery.py`).
- **Stage 02 verified:**
  - **Checkpoint 02A**: Identity feature (`digital_twin.features.identity`) with test-only in-memory storage (`TestOnlyInMemoryIdentityRepository`). Enforces Document 006 FR-01: verifies access when a user belongs to an assigned organization, denies access when a user attempts to access an unassigned organization, and denies unknown users (`tests/test_identity.py`).
  - **Checkpoint 02B**: Role-based machine registration capability (`can_register_machine`). Derived roles from stored membership records per Document 006 Section 2 and FR-01/FR-02: permits organization administrators in their own organization, denies members without registration permission, correctly handles dual-role users (admin in one org, member in another), and denies by default for unknown or inactive records (`tests/test_identity.py`).
  - **Checkpoint 02C**: Wired `can_register_machine` authorization check into `DigitalTwinApp.register_machine`. Requires caller identity and validates organization administrator permission before writing anything. Proved that an administrator can register in their own organization, the same administrator is denied in another organization, ordinary members are denied, and missing callers are denied. Proved denied attempts create no asset in storage (`tests/test_identity.py`). Enforced global machine ID uniqueness: duplicate machine IDs are rejected with a generic conflict response revealing no details of the existing asset; original owner, tenant, and display name are preserved for both same-org and cross-org attempts. Updated existing test fixtures across the test suite to use authorized test administrators.
  - **Checkpoint 02D**: Protected machine details (`get_machine`) and current twin reads (`get_twin_state`) through the application interface (`DigitalTwinApp`). Requires caller identity and verifies access against the machine's owning organization using `can_inspect_machine` (allowing active organization administrators in their own organization per Document 006 Section 2). Returns `None` identically for inaccessible machines, missing callers, and unknown machines, exposing zero machine details or existence. Tested own-organization admin reads (permitted), cross-organization admin reads (denied), missing caller reads (denied), ordinary member reads (denied), and verified identical outward results for inaccessible and unknown machines (`tests/test_identity.py`). Updated existing test fixtures to use authorized reads.
  - **Checkpoint 02E**: Source binding authorization and immutability (`DigitalTwinApp.bind_source`). Requires an authorized organization administrator determined from the machine's owning organization before writing. Denies missing callers, ordinary members, and administrators from another organization. Returns identical generic error type and message (`PermissionError: Machine not found or access denied`) for inaccessible machines and unknown machines, omitting caller, machine, and organization identifiers to prevent tenant probing and existence leakage. Verified that both foreign and unknown machine binding attempts produce identical denials and create no bindings. Protects existing bindings: duplicate source IDs are rejected with a generic conflict response (`ValueError("Source identifier already exists")`), preserving original machine association and permitted channels without movement or alteration. Updated existing test fixtures across the test suite (`tests/test_identity.py`).
  - **Checkpoint 02F**: Backend telemetry ingestion boundary source authorization, verified credential resolution, and atomic provisioning (`DigitalTwinApp.ingest_reading`, `DigitalTwinApp.bind_source`, `DigitalTwinApp.register_source_credential`). Resolves source identity from verified credentials independently of the reading payload (`SourceCredential`, `TestOnlyInMemoryIdentityRepository.source_credentials`) per Document 006 FR-02 and FR-03. A payload's `source_id` alone grants no access. Verifies credential matches payload source, registered machine, and permitted channels before writing to telemetry or updating twin. Denies missing or unrecognized credentials, credentials paired with another source ID, readings claiming a machine other than the registered machine (preventing cross-tenant spoofing), and unpermitted channels. Rejects duplicate credentials with a generic error (`ValueError: Credential already exists`) and preserves original source mappings; pre-checks credentials during combined binding to guarantee no partial binding is left behind upon rejection. Protects standalone credential provisioning by requiring organization administrator permission for the source's registered machine, denying unauthorized callers with generic errors. Synthetic credentials and machine details are omitted from all error messages. Updated existing test fixtures across the test suite (`tests/test_identity.py`).
  - **Checkpoint 02G**: Minimal in-process sign-in operation and deterministic credential verification (`DigitalTwinApp.sign_in`, `IdentityService.sign_in`). Returns verified user identity (`User`) only after a deterministic test-only credential verifier (`TestOnlyDeterministicCredentialVerifier`) accepts synthetic credentials for an active user per Document 006 FR-01. Sign-in failures are generic: raises `AuthenticationError("Invalid credentials")` (subclass of `PermissionError`) identically for invalid credentials, unknown users, and inactive users, omitting user IDs, emails, and credentials from error messages to prevent user enumeration. User registration is strictly create-only: rejects duplicate user IDs and duplicate emails under case-insensitive matching with a generic conflict message (`ValueError("User already exists")`), preserving original user records, credentials, and memberships. Proved that original credentials still sign in and attempted replacement credentials do not (`tests/test_identity.py`).
  - **Checkpoint 02H**: In-memory session management issued upon successful sign-in (`DigitalTwinApp.sign_in`, `DigitalTwinApp.resolve_session`, `IdentityService.resolve_session`). Employs opaque, securely generated tokens (`secrets.token_urlsafe(32)`) mapped to verified user IDs with configurable TTL in `TestOnlyInMemoryIdentityRepository.sessions`. Session token is excluded from dataclass representation (`repr=False`) so it is never leaked in string representations, logs, or traces, while remaining available to the caller on successful sign-in. `DigitalTwinApp` excludes unchecked session lookups (`get_session` removed from app facade), ensuring application callers must use `resolve_session()` so expiration and active-user checks always run; raw session lookups remain internal to test fixtures. Session resolution enforces token validity, expiration checks against a controllable clock (`set_clock`) to verify expiration boundaries deterministically without wall-clock sleep, and verifies the user remains active in the repository. Failed sign-in attempts issue no session tokens. Denials for missing, blank, unknown, expired, or deactivated-user tokens raise generic `AuthenticationError("Session invalid or expired")` with tokens and user IDs omitted from all error messages (`tests/test_identity.py`).
  - **Checkpoint 02I**: Protected machine details (`get_machine`) and current twin reads (`get_twin_state`) via session token resolution (`DigitalTwinApp.get_machine`, `DigitalTwinApp.get_twin_state`). Caller-supplied user ID path (`caller_user_id` and `user_id`) completely removed from both reads; caller identity is derived strictly by resolving the session token. Verifies session validity, active-user status, and expiration, then enforces owning organization administrator authorization. Returns identical outward result (`None`) for inaccessible machines, unknown machines, missing tokens, unknown tokens, and expired tokens, leaking zero asset or session details. Updated test fixtures across the test suite to establish sessions and pass `session_token` (`tests/test_identity.py`, `tests/test_rpm_slice.py`, `tests/test_deduplication.py`, `tests/test_late_delivery.py`).
  - **Checkpoint 02J**: Machine registration session wiring (`DigitalTwinApp.register_machine`). Caller-supplied user ID parameters (`caller_user_id` and `user_id`) completely removed; caller identity is derived strictly by resolving the session token. Verifies session validity and active-user status before enforcing organization administrator permission in the requested organization. Preserves duplicate machine ID checks (both same-tenant and cross-tenant duplicate attempts rejected with generic conflict error, preserving original owner and tenant). Denies missing, unknown, or expired sessions, ordinary members, and foreign organizations with generic errors, creating no asset in storage upon denial. Updated affected fixtures across the entire suite (`tests/test_identity.py`, `tests/test_rpm_slice.py`, `tests/test_deduplication.py`, `tests/test_late_delivery.py`).
  - **Checkpoint 02K**: Source binding and credential provisioning session wiring (`DigitalTwinApp.bind_source`, `DigitalTwinApp.register_source_credential`). Caller-supplied user ID parameters (`caller_user_id` and `user_id`) completely removed from both methods; caller identity is derived strictly by resolving the session token. Enforces organization administrator permission against the machine's stored owner before changing a binding or provisioning credentials. Preserves generic denials (`PermissionError: Machine not found or access denied` and `PermissionError: Source not found or access denied`), duplicate source ID rejection, duplicate credential rejection, and verified that rejected duplicate credentials leave no partial binding behind. Proved that denied requests leave records completely unchanged. Device telemetry remains on its existing verified source-credential path. Updated affected fixtures across the entire test suite (`tests/test_identity.py`, `tests/test_rpm_slice.py`, `tests/test_deduplication.py`, `tests/test_late_delivery.py`).
- **Stage 03 verified:**
  - **Checkpoint 03A**: Telemetry `observed_at` timestamp validation and offset ordering (`validate_iso_timestamp`, `TelemetryService.record_reading`, `TwinService.parse_iso_timestamp`, `TwinService.project_observation`). Enforces Document 006 FR-03 and Document 008 §3.1: validates `observed_at` before writing to telemetry history, reserving the event ID in deduplication index, or updating the twin. Requires a valid ISO 8601 timestamp with an explicit time zone (e.g. `Z`, `+00:00`, `+05:30`, `-04:00`). Rejects malformed strings (`"not-a-timestamp"`, `"2026-13-45T00:00:00Z"`, empty strings) and timezone-less timestamps (`"2026-11-24T16:00:00"`) with `ValueError`. Proved that a rejected reading cannot create a first twin snapshot, cannot alter an existing snapshot, leaves telemetry history completely unchanged, and does not reserve the event ID (a corrected reading with the same event ID is accepted without duplicate or conflict errors). Preserves the ordering of valid readings expressed with different UTC offsets across the twin projection lifecycle (`tests/test_telemetry_validation.py`).
  - **Checkpoint 03B**: Telemetry RPM value and unit validation (`validate_rpm_reading`, `DOCUMENTED_RPM_UNITS`, `TelemetryService.record_reading`). Enforces Document 006 FR-03 and Document 008 §3: validates RPM value and unit before writing telemetry history, reserving event ID, or updating the twin. Accepts finite numeric values (int, float), including valid zero RPM (`0.0`, `0`). Rejects booleans (`True`, `False`), missing (`None`) or nonnumeric values (strings, lists, dicts), `NaN`, positive and negative infinity, and missing or incompatible units with `ValueError`. Accepts documented RPM units (`"RPM"`, `"rpm"`, `"rev/min"`, `"revolutions per minute"`, `"r/min"`). Hardware-specific operating limits are left for the channel profile. Proved that rejected inputs leave telemetry history and twin snapshot completely unchanged, and verified that a corrected reading can reuse the same event ID (`tests/test_telemetry_validation.py`).
  - **Checkpoint 03C**: Versioned profile for simulated RPM channel, plausibility bounds, and profile boundary (`ChannelProfile`, `DEFAULT_SIMULATED_RPM_PROFILE`, `TelemetryService.register_channel_profile`, `TelemetryService.get_channel_profile`). Enforces Document 006 FR-03 and Document 008 §§2–3: defines a versioned channel profile with canonical unit (`"RPM"`), accepted unit aliases (`"RPM"`, `"rpm"`, `"rev/min"`, `"revolutions per minute"`, `"r/min"`), expected reporting interval (1.0s), and optional plausibility bounds. Preserves existing RPM behavior under the default unbounded profile (`plausibility_bounds=None`), accepting finite numeric values and zero RPM (`0.0`). Profile resolution remains encapsulated inside the telemetry feature: unauthenticated profile lookup and mutation methods (`register_channel_profile`, `get_channel_profile`) are excluded from `DigitalTwinApp`, with synthetic profiles configured strictly through test fixtures (`app.telemetry`) or dependency injection (`DigitalTwinApp(telemetry_service=...)`). When bounds are explicitly configured, values within bounds are accepted and stamped with `profile_version`, while out-of-bounds readings are rejected with `ValueError` before reserving the event ID, appending to telemetry history, or projecting to twin state. Proved that rejected out-of-bounds readings leave history and twin state unchanged, and a corrected reading within bounds can reuse the same event ID (`tests/test_telemetry_validation.py`).
  - **Checkpoint 03D**: Live twin freshness calculation, simulator pilot limit, and awaiting data state (`DigitalTwinApp.get_twin_state`, `TwinService`, `ChannelSnapshot.freshness`, `ChannelSnapshot.is_stale`, `ChannelSnapshot.is_fresh`, `ChannelSnapshot.status`). Enforces Document 008 §4: calculates live freshness dynamically on authorized live twin reads from the last valid RPM observation time and the applicable channel profile (`profile.expected_reporting_interval_seconds`). Applies the simulator pilot limit of three reporting intervals (default: 3.0s). Marks a reading stale only once it is older than that limit (`age_seconds > freshness_limit`). When stale, its value and timestamp remain visible. Tested exact boundary: at exactly 3.0s, the reading is not older than the limit and remains fresh. Tested reading becoming stale without receiving another packet when the clock advances. A registered channel that has never received a valid reading shows as `awaiting_data` with `value=None` and `freshness="awaiting_data"`. Verified that zero RPM (`0.0`) remains a valid reading, computes freshness, and is clearly distinguishable from awaiting data (`value=None`). Proved that calling `get_twin_state` has zero side effects on stored telemetry history. Synthetic intervals and controllable clocks verified deterministically (`tests/test_telemetry_validation.py`).
  - **Checkpoint 03E**: Internal evidence window construction, clock-stamped receipt, observation references, and session authorization (`EvidenceWindow`, `ObservationReference`, `TwinService.build_evidence_window`, `DigitalTwinApp.build_evidence_window`, `DigitalTwinApp.ingest_reading`). Enforces Document 008 §§2 and 5:
    - Receipt time override removed from `DigitalTwinApp.ingest_reading`; receipt time is stamped strictly from the backend clock (`self._clock()`), using existing controllable clock in tests.
    - Evidence window references are constructed from selected stored observations using the full observation identity `(source_id, run_scope, event_id)` (`ObservationReference`), preserving each observation's recorded provenance and profile version.
    - Window-level summary fields `source_provenance` and `profile_version` are set only when all selected observations agree on that field. For a mixed or empty window, the corresponding summary returns `None`, while exact values are preserved in each observation reference.
    - Captured readings are observed at or after start and before end ($start\_time \le observed\_at < end\_time$) provided the system received them by the processing cutoff ($received\_at \le cutoff\_time$).
    - Added focused tests verifying:
      1. A reading received after the cutoff is excluded from the window while entering telemetry history.
      2. Two sources bound to the same machine can reuse the same event ID without ambiguous references, uniquely identified by `(source_id, run_scope, event_id)`, and a mixed-source window returns `source_provenance is None` while preserving references.
      3. A channel profile change leaves earlier observations labelled with their original version in history and window references, and a mixed profile window returns `profile_version is None`.
      4. An empty evidence window contains zero references and returns `None` for both `source_provenance` and `profile_version`.
    - Retained tests for observation time boundaries (inclusive start, exclusive end), machine and run-scope isolation, late readings entering history while captured windows remain immutable, invalid time bounds rejection ($start\_time \ge end\_time$), and frozen dataclass immutability.
    - Retained session authorization: `DigitalTwinApp.build_evidence_window` verifies session token and caller inspection permission before reading telemetry history. Generic denial returns `None` for omitted, unknown, expired, or cross-tenant tokens without accessing telemetry history (`tests/test_telemetry_validation.py`).
  - **Checkpoint 03F**: Versioned temperature channel profile for motor housing, Celsius unit validation, and awaiting data state (`ChannelProfile`, `DEFAULT_SIMULATED_TEMPERATURE_PROFILE`, `validate_temperature_reading`, `validate_finite_number`, `TelemetryService`). Enforces Document 006 FR-03 and Document 008 §3:
    - Defines versioned temperature profile for named simulated measurement point (`measurement_point="motor_housing"`, `measurement_quantity="temperature"`) with canonical unit `°C`, accepted unit aliases (`"°C"`, `"degC"`, `"deg C"`, `"C"`, `"c"`, `"Celsius"`, `"celsius"`, `"degree Celsius"`, `"degrees Celsius"`), expected reporting interval (1.0s), and optional plausibility bounds (`plausibility_bounds=None` by default).
    - Reuses finite numeric validation (`validate_finite_number`) across telemetry channels, rejecting booleans, non-numeric types (`str`, `list`, `dict`), `None`, `NaN`, and positive/negative infinity. Rejects missing or incompatible units (e.g. `RPM`, `F`, `K`) with `ValueError`.
    - Proved that a valid Celsius reading reaches the `temperature` channel without changing `rpm`.
    - Proved that rejected inputs (incompatible unit, non-finite value) leave telemetry history and twin snapshot unchanged, and allow corrected retry reusing the same event ID.
    - Verified that a registered temperature channel displays `awaiting_data` with `value=None` before its first valid reading is ingested.
    - Verified that plausibility bounds apply only when explicitly configured on the temperature profile; the default unbounded profile accepts valid operating temperatures including negative temperatures and high values (`tests/test_telemetry_validation.py`).
  - **Checkpoint 03G**: Versioned vibration channel profile for motor housing, RMS non-negativity and m/s² unit validation, and channel isolation (`ChannelProfile`, `DEFAULT_SIMULATED_VIBRATION_PROFILE`, `validate_vibration_reading`, `TelemetryService`). Enforces Document 006 FR-03 and Document 008 §3:
    - Defines versioned profile for single-axis acceleration RMS vibration feature (`measurement_point="motor_housing"`, `measurement_quantity="acceleration_rms"`), with canonical unit `m/s²`, accepted unit aliases (`"m/s²"`, `"m/s^2"`, `"m/s2"`, `"m/(s^2)"`, `"m / s^2"`, `"m / s²"`, `"m/s**2"`, `"meters per second squared"`, `"metre per second squared"`, etc.), expected reporting interval (1.0s), axis (`axis="radial"`), and aggregation window (`aggregation_window_seconds=1.0`) documented separately from the reporting interval.
    - Reuses finite numeric validation (`validate_finite_number`) and rejects negative values (`val < 0.0`) because RMS acceleration is non-negative. Accepts valid zero vibration (`0.0 m/s²`). Rejects missing or incompatible units (e.g. `RPM`, `°C`, `m/s`, `Hz`, `A`) with `ValueError`.
    - Leaves hardware-specific upper bounds configurable in channel profile (`plausibility_bounds=(0.0, max_val)`), where readings within bounds are accepted and readings exceeding the upper bound are rejected; default unbounded profile accepts high fault-level vibration.
    - Proved that a valid vibration reading updates only its own channel without altering `rpm` or `temperature`.
    - Proved that rejected inputs (negative values, non-finite values, incompatible units) leave telemetry history and twin snapshot unchanged, and allow corrected retry reusing the same event ID.
    - Verified that a registered vibration channel displays `awaiting_data` with `value=None` and `unit="m/s²"` before its first valid reading is ingested (`tests/test_telemetry_validation.py`).
  - **Checkpoint 03H**: Versioned motor-supply current profile, RMS non-negativity and ampere unit validation, and channel isolation (`ChannelProfile`, `DEFAULT_SIMULATED_CURRENT_PROFILE`, `validate_current_reading`, `TelemetryService`). Enforces Document 006 FR-03 and Document 008 §3:
    - Defines versioned profile for motor-supply electrical current feature (`measurement_point="motor_supply"`, `measurement_quantity="current_rms"`), with canonical unit `A`, accepted unit aliases (`"A"`, `"a"`, `"amp"`, `"amps"`, `"ampere"`, `"amperes"`), expected reporting interval (1.0s), and aggregation window (`aggregation_window_seconds=1.0`) documented separately from the reporting interval.
    - Reuses finite numeric validation (`validate_finite_number`) and rejects negative values (`val < 0.0`) because RMS current is non-negative. Accepts valid zero current (`0.0 A`, de-energized/idle motor). Rejects missing or incompatible units (e.g. `RPM`, `°C`, `m/s²`, `volts`, `V`, `Hz`, `mA`) with `ValueError`.
    - Leaves hardware-specific upper bounds configurable in channel profile (`plausibility_bounds=(0.0, max_val)`), where readings within bounds are accepted and readings exceeding the upper bound are rejected; default unbounded profile accepts high inrush and motor stall currents.
    - Proved that a valid current reading updates its own channel while `rpm`, `temperature`, and `vibration` remain unchanged.
    - Proved that rejected inputs (negative values, non-finite values, incompatible units) leave telemetry history and twin snapshot unchanged, and allow corrected retry reusing the same event ID.
    - Verified that a registered current channel displays `awaiting_data` with `value=None` and `unit="A"` before its first valid reading is ingested (`tests/test_telemetry_validation.py`).
  - **Checkpoint 03I**: Minimal HTTP read adapter for twin state, session token authorization header, Cache-Control, and channel projection serialization (`TwinHttpAdapter`, `DigitalTwinHttpApp`, `SanitizedWSGIRequestHandler`, `HttpResponse`, `digital_twin.features.twins.api`, `digital_twin.app.api`). Enforces Document 007 §5 and Document 032 Stage 03:
    - Implemented transport adapter for `GET /v1/machines/{id}/twin`. Delegates to session-protected application method `DigitalTwinApp.get_twin_state`.
    - Sets `Cache-Control: no-store` on all successful twin responses (200 OK) and masked denials (404 Not Found).
    - Accepts session token via `Authorization` header (`Bearer <token>` or raw `<token>`). Keeps session tokens strictly out of URLs, query strings, logs, and response bodies.
    - Verified that query parameters grant zero access: requests supplying tokens in query parameters without an Authorization header return masked `404 Not Found` with `Cache-Control: no-store`.
    - Configured local test server (`SanitizedWSGIRequestHandler`) to omit query strings from request line logs, preventing accidental credential/parameter leakage.
    - Verified in loopback tests with synthetic values that the session token sent in the Authorization header is absent from both the response and captured server logs.
    - Verified that an authorized request returns all four registered channels (`rpm`, `temperature`, `vibration`, `current`) with their respective values, units, timestamps, freshness (`fresh`), and source provenance (`simulated`).
    - Verified that registered channels prior to receiving data display `freshness="awaiting_data"`, `value=None`, canonical units, and `source_provenance`.
    - Verified that a foreign machine and an unknown machine produce the exact same outward response (`404 Not Found` with generic `{"error": "Machine not found or access denied"}` and `Cache-Control: no-store`). Missing, unknown, expired, and ordinary member session tokens return the same outward 404 response, preventing machine existence probing and tenant leakage.
    - Non-GET requests return `405 Method Not Allowed` with `Allow: GET`. Unmatched routes return `404 Not Found`.
    - Verified both in-memory via synthetic test client and over a real local loopback socket HTTP server using standard library `wsgiref.simple_server` and `urllib.request` (`tests/test_twin_http_adapter.py`).
  - **Checkpoint 03J**: React Twin Monitor feature component, 4-channel live display, in-memory session token transmission, and access denial data clearing (`web/src/features/twin_monitor/TwinMonitor.jsx`, `web/src/features/twin_monitor/TwinMonitor.css`, `web/src/app/App.jsx`, `backend/src/digital_twin/run_local_server.py`). Enforces Document 007 §5 and Document 032 Stage 03:
    - Created React twin monitor under `web/src/features/twin_monitor/` using modern card layout and responsive container styling.
    - Fetches `GET /v1/machines/{id}/twin` through the local test setup and displays all four channels (`rpm`, `temperature`, `vibration`, `current`) with values, canonical units, observation timestamps, freshness badges (`Fresh`, `Stale`, `Awaiting Data`), and source provenance.
    - Preserves numeric zero (`0` or `0.0`, e.g. stationary motor speed or 0 A de-energized current) as a valid numeric measurement distinct from unavailable readings.
    - Displays loading state banner (`role="status" aria-busy="true"`) and generic access error banner (`role="alert"`) on denial.
    - Enforces security requirement: a denied request (404 Not Found, foreign machine, invalid/expired token, network failure) completely clears previous machine data (`setTwinState(null)`), ensuring no previous machine state remains visible.
    - Associates loaded readings directly with the machine and session selection that produced them (`loadedRecord: { machineId, sessionToken, data }`).
    - Renders readings only when that selection matches the current one (`isSelectionMatch = loadedRecord.machineId === cleanMachineId && loadedRecord.sessionToken === cleanSessionToken`), guaranteeing that the first committed render after changing the machine or session contains zero previous readings, even before any effect or state update executes.
    - Cancels and ignores superseded requests using `activeRequestIdRef` and `AbortController`: if a prior request resolves after a newer request has been initiated or resolved, its result is completely ignored and cannot overwrite the current view, loading state, or error.
    - Added deterministic regression tests verifying:
      1. Starting an authorized request, switching to a machine that returns a denial, and resolving the old request last leaves the denial visible and the old readings never reappear.
      2. The very first committed render after changing the machine selection displays zero previous readings.
      3. The very first committed render after changing the session token displays zero previous readings.
    - Accepts runtime synthetic session token supplied in memory, omits it from URLs, query parameters, `localStorage`, and `sessionStorage`, and transmits it strictly in the `Authorization: Bearer <token>` HTTP request header.
    - Added CORS preflight (`OPTIONS` -> 204 No Content) and CORS headers to `TwinHttpAdapter` for seamless frontend-backend integration.
    - Verified with 9 unit tests (`web/src/features/twin_monitor/TwinMonitor.test.jsx`) and 4 live HTTP integration tests against a running backend server (`web/src/features/twin_monitor/TwinMonitor.integration.test.jsx`).
    - Verified authorized load of all 4 channels, immediate wiping of previous data upon access denial, invalid token rejection, and `awaiting_data` state for standby machines.
  - **Checkpoint 03K**: Read-only machine list endpoint `GET /v1/machines`, session caller resolution, stable machine ordering, and tenant-scoped inspection boundaries (`AssetService.list_machines`, `DigitalTwinApp.list_machines`, `AssetHttpAdapter`, `digital_twin.features.assets.api`, `DigitalTwinHttpApp`, `tests/test_machines_http_adapter.py`). Enforces Document 006 FR-01, Document 007 §5, and Document 032 Stage 03:
    - Added `list_machines` to `AssetService` supporting tenant filtering in test-only in-memory storage.
    - Added session-protected `DigitalTwinApp.list_machines(session_token)` resolving caller identity from verified session token, filtering machines via `can_inspect_machine` against each machine's owning tenant, and sorting in stable alphabetical order by `machine_id`. Missing, unknown, or expired session tokens return `None` without leaking asset existence or details.
    - Implemented `AssetHttpAdapter` exposing read-only `GET /v1/machines` with `Cache-Control: no-store` on both successful and denied responses, and CORS support.
    - Non-GET requests return `405 Method Not Allowed` with `Allow: GET`.
    - Tested with two organizations: verified that each administrator sees only their own machines in stable order, and foreign machines are completely excluded from the payload.
    - Verified that an authorized administrator for an organization with no machines receives an empty list (`{"machines": []}` and in-process `[]`).
    - Verified that missing, unknown, or expired sessions receive a generic denial (`401 Unauthorized` with `{"error": "Access denied"}` and `Cache-Control: no-store`), receiving zero machine data.
    - Verified that query parameters grant zero access, and loopback socket tests confirm tokens sent in Authorization headers never leak into response bodies or sanitized server logs.
  - **Checkpoint 03L**: Read-only machine registry UI, session-based machine selection, immediate cross-tenant cache clearing, and integrated twin monitor display (`web/src/features/machine_registry/MachineRegistry.jsx`, `web/src/features/machine_registry/MachineRegistry.css`, `web/src/features/machine_registry/index.js`, `web/src/app/App.jsx`, `web/src/features/machine_registry/MachineRegistry.test.jsx`, `web/src/features/machine_registry/MachineRegistry.integration.test.jsx`, `web/src/app/App.test.jsx`). Enforces Document 006 FR-01, Document 007 §5, and Document 032 Stage 03:
    - Built read-only machine registry under `web/src/features/machine_registry/` with accessible button cards, badges, and responsive sidebar layout.
    - Loads `GET /v1/machines` using runtime in-memory session token transmitted strictly in the `Authorization: Bearer <token>` HTTP header.
    - Displays machine names and machine IDs in stable order.
    - Selecting a machine notifies the caller via `onSelectMachine(machineId)` and highlights the card as active (`aria-pressed={true}` and "● Active Twin" badge).
    - Renders loading indicator (`role="status" aria-busy="true"`), empty state (`data-testid="registry-empty"`), and generic access-denied state (`data-testid="registry-error"`).
    - Enforces dual-layer session synchronization: associates loaded machines directly with the session token that produced them (`loadedRecord: { sessionToken, machines }`). Synchronous render guard (`isSessionMatch = loadedRecord.sessionToken === cleanSessionToken`) ensures that on the very first committed render after changing session token, previous machine lists are synchronously `null` before any effect or state update executes.
    - When session changes in `App.jsx`, immediately clears both the machine list and the selected twin (`setSelectedMachineId(null)`), completely wiping previous telemetry.
    - Ignores responses from superseded requests using `activeRequestIdRef` and request abort controller: delayed responses from prior sessions cannot overwrite the active view, loading state, or error.
    - Integrated side-by-side with `TwinMonitor` in `web/src/app/App.jsx`, supporting runtime session token input and quick presets for MotorCorp (`token-admin-motorcorp`), ForeignCorp (`token-admin-foreign`), EmptyCorp (`token-admin-empty`), and Invalid Token (`invalid-token-xyz`).
    - Verified with 8 unit tests (`web/src/features/machine_registry/MachineRegistry.test.jsx`), 5 live integration tests against the running multi-threaded backend server (`web/src/features/machine_registry/MachineRegistry.integration.test.jsx`), and 2 full application integration tests (`web/src/app/App.test.jsx`).
    - Verified that switching between two authorized sessions (`token-admin-motorcorp` and `token-admin-foreign`) never shows the previous organization's list or twin readings.
  - **Checkpoint 04A**: Run-scope separation for digital twin state, controlled internal replay fixture, and replay/live snapshot isolation (`digital_twin.features.twins.service`, `digital_twin.features.simulation.replay`, `digital_twin.app.wiring`, `digital_twin.features.twins.api`, `tests/test_replay_isolation.py`). Enforces Document 008 §§2, 8 and Document 032 Stage 04:
    - Separated twin state by machine and run scope: `TwinState` records `machine_id` and `run_scope` (defaulting to `"live"`).
    - Implemented `TwinStorage` dual-keyed storage dictionary in `TestOnlyInMemoryTwinRepository` supporting both `(machine_id, run_scope)` tuples and string keys `machine_id` (defaulting to `"live"`) for 100% backward compatibility.
    - Updated `TwinService.project_observation` to key twin snapshots strictly by `(observation.machine_id, observation.run_scope)`.
    - Updated `TwinService.get_twin_state` and `DigitalTwinApp.get_twin_state` to support `run_scope` (defaulting to `"live"`), returning scope-isolated snapshots.
    - Kept browser and HTTP twin reads (`GET /v1/machines/{id}/twin`) strictly on the `"live"` scope.
    - Implemented `ControlledReplayFixture` and `ReplayReading` in `backend/src/digital_twin/features/simulation/replay.py` enforcing that replay run scopes must be distinct from `"live"`.
    - Verified for the same machine: ingesting a live RPM reading (`1750.0 RPM` at `16:00:00Z`) followed by a replay reading with a later observation time (`16:05:00Z`) and a different value (`1825.0 RPM`) in `run_scope="replay-run-alpha"` leaves the live backend read and HTTP response showing `1750.0 RPM`, while `1825.0 RPM` is available only in `"replay-run-alpha"`.
    - Verified that two replay scopes (`replay-exp-01` and `replay-exp-02`) remain completely independent of each other and of the live scope.
    - Verified that deduplication is scoped by `(source_id, run_scope, event_id)`, and multi-channel replay streams preserve live snapshot integrity.
  - **Checkpoint 04B**: Deterministic healthy motor generator, seed-based repeatable simulation, UTC normalization, sub-second fractional timestamps, and telemetry payload purity (`digital_twin.features.simulation.generator`, `digital_twin.features.simulation`, `tests/test_healthy_generator.py`). Enforces Document 008 §8 and Document 032 Stage 04:
    - Implemented `HealthyGeneratorConfig`, `HealthyMotorGenerator`, `format_observation_timestamp`, and `generate_healthy_stream` under `backend/src/digital_twin/features/simulation/generator.py`.
    - Converts configured start times with non-UTC timezone offsets (e.g. `+05:30`) to UTC (`.astimezone(timezone.utc)`) before generating observation timestamps.
    - Preserves fractional seconds (e.g. `.250Z`, `.500Z`, `.750Z`) when reporting intervals are below one second, while emitting standard `Z` timestamps when microseconds are zero.
    - Given an explicit start time, duration, reporting interval, and seed, produces an ordered stream of simulated RPM, temperature, vibration RMS, and current RMS readings (`ReplayReading`).
    - Uses existing canonical channel units (`"RPM"`, `"°C"`, `"m/s²"`, `"A"`) and valid healthy numeric ranges (RPM ~ 1750 ± 20, temperature ~ 60–65 °C, vibration ~ 2.0–2.8 m/s², current ~ 8.8–9.8 A).
    - Generates observation timestamps and event identifiers (`evt-sim-<seed>-<step>-<channel>`) deterministically from the seed and step index.
    - Confirms all four channels sampled at the same step share the exact same timestamp.
    - Keeps scenario labels (e.g. `'healthy'`) strictly out of the telemetry payload.
    - Verified with 7 unit tests (`tests/test_healthy_generator.py`):
      1. Identical configuration and seed produce 100% identical readings and event IDs.
      2. Different seeds produce distinct pseudorandom noise and variation.
      3. Channel units and values adhere to validity rules and non-negative RMS constraints.
      4. Scenario labels and metadata are completely excluded from reading payloads.
      5. Sub-second regression test: starting at `2026-11-24T21:30:00+05:30` with 1.0s duration and 250 ms interval confirms the 4 RPM readings start at `16:00:00Z` and advance by exactly 250 ms (`16:00:00.250Z`, `16:00:00.500Z`, `16:00:00.750Z`), and all channels in each step share identical timestamps.
      6. Invalid configurations (non-positive durations, non-positive intervals, malformed timestamps) are safely rejected.
      7. Ingesting the generated stream via `ControlledReplayFixture.replay_stream` into an isolated replay run scope leaves live twin state and live HTTP responses completely untouched.
  - **Checkpoint 04C**: FLT-001 Overheating fault scenario generator, baseline-paired load comparison, onset boundary, and replay isolation (`digital_twin.features.simulation.overheating`, `digital_twin.features.simulation`, `tests/test_overheating_scenario.py`). Enforces Document 008 §8 and Document 032 Stage 04:
    - Implemented `OverheatingScenarioConfig`, `OverheatingScenarioGenerator`, `ScenarioEpisode`, and `generate_overheating_stream` under `backend/src/digital_twin/features/simulation/overheating.py`.
    - Derives baseline from `HealthyMotorGenerator`: before onset (`elapsed <= onset_seconds`), all readings across all four channels match the healthy run with the same seed 100%.
    - After onset (`elapsed > onset_seconds`), only temperature rises gradually relative to healthy baseline up to `temperature_rise`, allowing thermal comparison at the exact same simulated load.
    - RPM, vibration RMS, and current RMS remain 100% identical to the healthy baseline across the entire run.
    - Keeps fault label (`'FLT-001'`), scenario name (`'Overheating'`), and onset metadata strictly outside telemetry payloads and event IDs, packaging them in evaluator-side `ScenarioEpisode`.
    - Enforces emission validation: rejects any configuration that produces zero temperature readings above the paired healthy baseline (based on emitted timestamps and values) with a clear `ValueError` before returning a labeled episode.
    - Verified with 7 unit tests (`tests/test_overheating_scenario.py`):
      1. Readings before onset match healthy run with identical seed 100% across all 4 channels.
      2. Temperature rises gradually and monotonically post-onset relative to healthy baseline, reaching configured rise.
      3. RPM, vibration, and current remain 100% identical to healthy baseline across entire run.
      4. Telemetry payloads and event IDs contain zero fault labels or onset metadata.
      5. Invalid configurations (negative onset, onset > duration, non-positive rise) are safely rejected.
      6. Regression test: 4-second run with 1-second interval and 3.5-second onset (producing no post-onset samples) is rejected with `ValueError` on `generate()` and `generate_episode()`, while an onset early enough (2.0s) to produce a measurable rise succeeds.
      7. Ingesting overheating replay stream via `ControlledReplayFixture.replay_stream` into an isolated replay run scope leaves live twin state and live HTTP responses completely untouched.
  - **Checkpoint 04D**: FLT-002 Mechanical Overload fault scenario generator, baseline-paired load comparison, current & temperature rise, optional RPM reduction, vibration invariance, and replay isolation (`digital_twin.features.simulation.overload`, `digital_twin.features.simulation`, `tests/test_overload_scenario.py`). Enforces Document 008 §8 and Document 032 Stage 04:
    - Implemented `MechanicalOverloadScenarioConfig`, `MechanicalOverloadScenarioGenerator`, and `generate_mechanical_overload_stream` under `backend/src/digital_twin/features/simulation/overload.py`.
    - Derives baseline from `HealthyMotorGenerator` with identical seed: at and before onset (`elapsed <= onset_seconds`), all readings across all four channels match the healthy run 100%.
    - After onset (`elapsed > onset_seconds`):
      - Stator current increases above healthy baseline (`curr_addition = round(current_rise * (0.80 + 0.20 * progress), 2)`).
      - Housing temperature rises gradually above healthy baseline (`temp_addition = round(temperature_rise * progress, 1)`).
      - Motor speed (RPM) optionally reduces if `rpm_drop > 0` (`rpm_reduction = round(rpm_drop * (0.75 + 0.25 * progress), 1)`), reflecting induction motor rotor slip under heavy mechanical resistance. When `rpm_drop == 0.0`, RPM remains 100% identical to baseline.
      - Vibration RMS remains completely unchanged across the entire run, preserving physical fault distinctiveness from rotor unbalance (FLT-003) and bearing degradation (FLT-004).
    - Stores fault label (`'FLT-002'`), scenario name (`'Mechanical Overload'`), and onset metadata strictly outside telemetry payloads and event IDs, packaging them in evaluator-side `ScenarioEpisode`.
    - Enforces emission validation: rejects configurations producing no measurable overload (both current and temperature rise) across emitted samples with a clear `ValueError`.
    - Verified with 8 unit tests (`tests/test_overload_scenario.py`):
      1. Readings at and before onset match healthy run with identical seed 100% across all 4 channels.
      2. After onset, current steps up and temperature rises gradually while RPM exhibits configured reduction.
      3. Vibration RMS remains 100% identical to healthy baseline across the entire run.
      4. Telemetry payloads and event IDs contain zero fault labels or onset metadata.
      5. Optional `rpm_drop=0.0` leaves RPM 100% identical to baseline.
      6. Invalid configurations (negative onset, onset > duration, negative current rise, negative rpm drop) raise `ValueError`.
      7. Rejects configurations producing no measurable overload in emitted samples with `ValueError`.
      8. Ingesting mechanical overload stream via `ControlledReplayFixture.replay_stream` into an isolated replay run scope leaves live twin state and live HTTP responses completely untouched.
  - **Checkpoint 04E**: FLT-003 Rotor Imbalance fault scenario generator, baseline-paired load comparison, radial acceleration RMS vibration elevation, channel isolation, and replay isolation (`digital_twin.features.simulation.imbalance`, `digital_twin.features.simulation`, `tests/test_imbalance_scenario.py`). Enforces Document 008 §8 and Document 032 Stage 04:
    - Implemented `RotorImbalanceScenarioConfig`, `RotorImbalanceScenarioGenerator`, and `generate_rotor_imbalance_stream` under `backend/src/digital_twin/features/simulation/imbalance.py`.
    - Derives baseline from `HealthyMotorGenerator` with identical seed: at and before onset (`elapsed <= onset_seconds`), all readings across all four channels match the healthy run 100%.
    - After onset (`elapsed > onset_seconds`):
      - Radial acceleration RMS vibration in `m/s²` steps up measurably and progresses (`vib_addition = round(vibration_rise * (0.80 + 0.20 * progress), 2)`), modeling the immediate 1X centrifugal unbalance force $F = m r \omega^2$ on the rotor.
      - RPM, housing temperature, and motor-supply current remain 100% identical to the healthy baseline across the entire duration.
      - The sensor profile exposes aggregate RMS, so frequency, spectral bins, and order features remain strictly excluded from generated telemetry payloads.
    - Stores fault label (`'FLT-003'`), scenario name (`'Rotor Imbalance'`), and onset metadata strictly outside telemetry payloads and event IDs, packaging them in evaluator-side `ScenarioEpisode`.
    - Enforces emission validation: rejects configurations producing no measurable vibration rise across emitted samples with a clear `ValueError`.
    - Verified with 8 unit tests (`tests/test_imbalance_scenario.py`):
      1. Readings at and before onset match healthy run with identical seed 100% across all 4 channels.
      2. After onset, vibration RMS rises measurably above healthy baseline and increases monotonically, approaching configured rise.
      3. RPM, temperature, and current remain 100% identical to healthy baseline across the entire run.
      4. Telemetry payloads and event IDs contain zero fault labels or onset metadata.
      5. Standard 4-channel schema with aggregate scalar float RMS values; zero spectral or order features in telemetry.
      6. Invalid configurations (negative onset, onset > duration, negative duration, negative interval, non-positive vibration rise, malformed timestamps) raise `ValueError`.
      7. Rejects configurations producing no measurable change in emitted samples with `ValueError`.
      8. Ingesting rotor imbalance stream via `ControlledReplayFixture.replay_stream` into an isolated replay run scope leaves live twin state and live HTTP responses completely untouched.
  - **Checkpoint 04F**: FLT-004 Bearing Degradation fault scenario generator, baseline-paired load comparison, gradual aggregate vibration elevation, configurable temperature rise, diagnostic ambiguity overlap with FLT-003, and replay isolation (`digital_twin.features.simulation.bearing`, `digital_twin.features.simulation`, `tests/test_bearing_scenario.py`). Enforces Document 008 §8 and Document 032 Stage 04:
    - Implemented `BearingDegradationScenarioConfig`, `BearingDegradationScenarioGenerator`, and `generate_bearing_degradation_stream` under `backend/src/digital_twin/features/simulation/bearing.py`.
    - Derives baseline from `HealthyMotorGenerator` with identical seed: all channels remain 100% identical to baseline through onset (`elapsed <= onset_seconds`).
    - After onset (`elapsed > onset_seconds`):
      - Radial acceleration RMS vibration in `m/s²` rises gradually and monotonically over time (`vib_addition = round(vibration_rise * progress, 2)`), capturing progressive bearing element flaking and raceway fatigue.
      - Supports configurable thermal rise: when `temperature_rise > 0`, housing temperature rises gradually (`temp_addition = round(temperature_rise * progress, 1)`) due to bearing frictional heating; when `temperature_rise == 0.0`, temperature remains 100% identical to healthy baseline.
      - Motor speed (RPM) and motor-supply current (A) remain 100% identical to the healthy baseline across the entire run.
      - Sensor profile exposes aggregate scalar RMS only; frequency, FFT bins, and bearing fault order harmonics (BPFO/BPFI/BSF) remain strictly excluded from telemetry payloads.
    - Demonstrates observable diagnostic ambiguity: vibration-only bearing degradation (`temperature_rise == 0.0`) with equal onset and vibration rise produces scalar telemetry overlapping the aggregate RMS range of rotor imbalance (FLT-003) at comparable load and speed, establishing the baseline ambiguity evaluated by CVFKS and D2 in later stages.
    - Stores fault label (`'FLT-004'`), scenario name (`'Bearing Degradation'`), and onset metadata strictly outside telemetry payloads and event IDs, packaging them in evaluator-side `ScenarioEpisode`.
    - Enforces emission validation: rejects configurations producing no observable change in emitted samples with a clear `ValueError`.
    - Verified with 9 unit tests (`tests/test_bearing_scenario.py`):
      1. All channels remain 100% identical to healthy baseline through onset.
      2. After onset, aggregate vibration rises gradually and increases monotonically over time.
      3. Temperature rises gradually when `temperature_rise > 0`, and stays 100% identical to baseline when `0.0`.
      4. Unaffected channels (RPM and current) stay 100% identical to baseline across entire run.
      5. Vibration-only case overlaps the RMS range of rotor imbalance (FLT-003) while scalar telemetry excludes frequency features.
      6. Telemetry payloads and event IDs contain zero fault labels or onset metadata.
      7. Invalid configurations (negative onset, onset > duration, negative duration, negative interval, non-positive vibration rise, negative temperature rise, malformed timestamps) raise `ValueError`.
      8. Rejects configurations producing no observable change in emitted samples with `ValueError`.
      9. Ingesting bearing degradation stream via `ControlledReplayFixture.replay_stream` into an isolated replay run scope leaves live twin state and live HTTP responses completely untouched.
  - **Checkpoint 04G**: FLT-005 Sensor Malfunction fault scenario generator, baseline-paired stream, configurable dropout interval, missing sample representation, channel recovery, and replay isolation (`digital_twin.features.simulation.malfunction`, `digital_twin.features.simulation`, `tests/test_malfunction_scenario.py`). Enforces Document 008 §8 and Document 032 Stage 04:
    - Implemented `SensorMalfunctionScenarioConfig`, `SensorMalfunctionScenarioGenerator`, and `generate_sensor_malfunction_stream` under `backend/src/digital_twin/features/simulation/malfunction.py`.
    - Derives baseline from `HealthyMotorGenerator` with identical seed: all channels remain 100% identical to baseline outside the dropout interval.
    - During the configurable dropout interval $[start, end)$:
      - Readings from one named channel (`dropout_channel`, e.g. `"vibration"`, `"temperature"`, `"rpm"`, `"current"`) are completely omitted from the emitted stream.
      - Represents the dropout strictly as missing samples; valid numeric zero (`0.0`) never stands in for missing data, ensuring genuine physical zeros (e.g. de-energized current or stationary motor speed) are never confused with sensor dropout.
      - All other channels retain their exact healthy baseline values, units, timestamps, and event IDs.
    - Exact interval boundaries & channel recovery: readings on the named channel are present before `dropout_start_seconds`, omitted during $[start, end)$, and recover immediately at and after `dropout_end_seconds`.
    - Stores fault label (`'FLT-005'`), scenario name (`'Sensor Malfunction'`), and interval metadata strictly outside telemetry payloads and event IDs, packaging them in evaluator-side `ScenarioEpisode`.
    - Enforces emission validation: rejects configurations that omit zero samples in the emitted stream (e.g. sub-interval falling between discrete sample points or interval past run duration) with a clear `ValueError`.
    - Verified with 9 unit tests (`tests/test_malfunction_scenario.py`):
      1. Exact dropout interval boundaries: present before start, omitted during $[start, end)$, and present at/after end.
      2. Full channel recovery when dropout ends within the run, matching healthy baseline readings.
      3. Unaffected channels stay 100% identical in values, timestamps, units, and event IDs across the entire run.
      4. Dropout represented as sample omission, ensuring zero never stands in for missing data.
      5. Telemetry payloads and event IDs contain zero fault labels or interval metadata.
      6. Invalid configurations (invalid channel, negative start, end <= start, start >= duration, negative duration, negative interval, malformed timestamps) raise `ValueError`.
      7. Rejects configurations omitting zero samples in emitted stream with `ValueError`.
      8. Dropout works across all documented channels (`rpm`, `temperature`, `vibration`, `current`).
      9. Ingesting sensor malfunction stream via `ControlledReplayFixture.replay_stream` into an isolated replay run scope leaves live twin state and live HTTP responses completely untouched.
  - **Checkpoint 04H**: FLT-006 Motor Stall fault scenario generator, baseline-paired stream, speed drop to zero RPM, elevated locked-rotor current, valid zero-reading contract, paired current validation, and replay isolation (`digital_twin.features.simulation.stall`, `digital_twin.features.simulation`, `tests/test_stall_scenario.py`). Enforces Document 008 §8 and Document 032 Stage 04:
    - Implemented `MotorStallScenarioConfig`, `MotorStallScenarioGenerator`, and `generate_motor_stall_stream` under `backend/src/digital_twin/features/simulation/stall.py`.
    - Derives baseline from `HealthyMotorGenerator` with identical seed: all readings remain 100% identical to baseline through the configured onset (`elapsed <= onset_seconds`).
    - After onset (`elapsed > onset_seconds`):
      - Rotor speed drops to zero RPM (`value = 0.0`, `unit = "RPM"`). Zero RPM is explicitly emitted as a valid numeric reading, ensuring that locked-rotor stall remains cleanly distinguishable from sensor dropout (which omits samples entirely) and awaiting-data states (`value = None`).
      - Motor current steps up to abnormal locked-rotor stall current (`stall_current = 48.0` A, reflecting typical 5x–6x induction motor inrush under locked rotor). Current values and stall_current settings are documented as synthetic scenario parameters.
      - Compares each emitted post-onset current reading, after rounding, with its same-time healthy baseline; rejects configurations where a zero-RPM stall sample would have equal or lower current than its paired baseline with a clear `ValueError`.
      - Housing temperature and radial vibration remain 100% identical to the healthy baseline for this checkpoint.
    - Stores fault label (`'FLT-006'`), scenario name (`'Motor Stall'`), and onset metadata strictly outside telemetry payloads and event IDs, packaging them in evaluator-side `ScenarioEpisode`.
    - Enforces emission validation: rejects configurations producing zero stall samples in the emitted stream (e.g. onset scheduled at or past run duration) with a clear `ValueError`.
    - Verified with 9 unit tests (`tests/test_stall_scenario.py`):
      1. All readings across all four channels match healthy baseline 100% through onset.
      2. After onset, RPM drops to zero and supply current elevates to abnormal stall current.
      3. Zero RPM is explicitly emitted as a valid numeric reading with all 4 channels present per step, distinct from sample omission in dropout.
      4. Temperature and vibration remain completely unchanged across the entire run.
      5. Telemetry payloads and event IDs contain zero fault labels or onset metadata.
      6. Invalid configurations (negative onset, onset > duration, non-positive duration, non-positive interval, non-positive stall current, malformed timestamps) raise `ValueError`.
      7. Rejects configurations producing no stall sample in emitted stream with `ValueError`.
      8. Regression test: rejects `stall_current=1.0` producing equal or lower current than paired baseline (synthetic scenario setting).
      9. Ingesting motor stall stream via `ControlledReplayFixture.replay_stream` into an isolated replay run scope leaves live twin state and live HTTP responses completely untouched.
- **Stage 05 verified:**
  - **Checkpoint 05A**: Versioned temperature threshold rule, evidence window evaluation, triggering reference recording, and paired replay comparison (`digital_twin.features.anomaly_detection.rules`, `digital_twin.features.anomaly_detection`, `digital_twin.app.wiring`, `tests/test_temperature_threshold_rule.py`). Enforces Document 010 §4.1 and Document 032 Stage 05:
    - Implemented `TemperatureThresholdRule`, `ThresholdAlert`, `ThresholdEvaluationResult`, `ThresholdStatus`, and `WindowBounds` under `backend/src/digital_twin/features/anomaly_detection/`.
    - Evaluates stored Celsius observations selected by an immutable evidence window (`EvidenceWindow.references`).
    - Alerts strictly when a measured value exceeds the configured threshold (`measured_value > threshold_celsius`). Values equal to or below the threshold remain normal.
    - Accurately records triggering observation reference `(source_id, run_scope, event_id)`, measured value, threshold, window bounds `(start_time, end_time)`, rule ID, and rule version.
    - Builds each alert's triggering reference directly from the verified stored observation, preserving its genuine source ID, run scope, event ID, provenance, and profile version even if the supplied evidence window contained unverified or mismatched metadata claims.
    - Requires a valid session token and machine inspection permission before reading telemetry history. Omitted session token (`None` or empty) returns `None` and never accesses telemetry history.
    - Keeps the internal rule evaluator independent of session handling.
    - Before evaluating, verifies that each supplied observation reference resolves to a stored reading for the window's machine, run scope, channel, time bounds (`start_time <= observed_at < end_time`), and receipt cutoff (`received_at <= cutoff_time`).
    - Rejects mismatched references (missing observation, foreign machine, run scope mismatch, channel mismatch, out-of-bounds timestamp, or arrival after cutoff) without returning any reading or alert details (`None`).
    - An authorized empty window (`references=()`) reports `insufficient_data` without error.
    - Verified with 14 unit tests (`tests/test_temperature_threshold_rule.py`):
      1. Values strictly below threshold produce normal status without alert.
      2. Values exactly equal to threshold produce normal status (strictly above condition enforced).
      3. Values strictly above threshold trigger alert with all required metadata recorded.
      4. Empty window reports insufficient data.
      5. Window containing only non-temperature observations reports insufficient data.
      6. First exceeding observation recorded as triggering reference when multiple readings exceed.
      7. Paired healthy and FLT-001 replays evaluated using documented synthetic threshold (75.0 °C): healthy operates at ~62 °C and stays normal; FLT-001 reaches ~87 °C and triggers alert with triggering reference and bounds recorded.
      8. Tenant authorization enforced on `DigitalTwinApp.evaluate_temperature_threshold`: missing, foreign, or invalid sessions denied.
      9. Regression test: omitted session returns `None` and never reads telemetry (verified via spy).
      10. Regression test: authorized window containing a foreign machine's reference is rejected prior to evaluation, returning `None`.
      11. Authorized empty window reports `insufficient_data`.
      12. Mismatched references (unknown reference, scope mismatch, channel mismatch, early observation, late observation, cutoff exceeded) rejected without reading or alert details.
      13. Regression test: valid observation identity with mismatched provenance and profile metadata in supplied window produces an alert accurately reporting the verified stored metadata (`provenance="simulated"`, `profile_version="1.0.0"`).
      14. Rule configuration validation (rejects non-numeric threshold, empty rule ID, or empty version).
  - **Checkpoint 05B**: Temperature evidence window reporting slot coverage, burst suppression, and deterministic median extraction (`digital_twin.features.anomaly_detection.features`, `digital_twin.features.anomaly_detection`, `digital_twin.app.wiring`, `tests/test_temperature_features.py`). Enforces Document 010 §3 and Document 032 Stage 05:
    - Implemented `TemperatureWindowSummary` and `extract_temperature_window_features` under `backend/src/digital_twin/features/anomaly_detection/features.py`.
    - Evaluates stored temperature observations selected by an immutable evidence window (`EvidenceWindow.references`).
    - Counts expected reporting slots over the window duration using the applicable channel profile's expected interval, counting every reporting slot whose start lies within the half-open window `[start, end)`, including a final partial slot.
    - Keeps the end timestamp exclusive and counts at most one valid sample per slot so duplicate delivery and bursts cannot inflate coverage.
    - Records expected slot count, valid slot count, and the resulting coverage.
    - Uses 80% (0.8) as the proposed pilot minimum coverage.
    - At or above minimum coverage (>= 80%), deterministically selects one reading per occupied slot (earliest observation timestamp with event ID tie-breaker) and calculates the median Celsius value across occupied slots.
    - Below minimum coverage (< 80%), reports status `insufficient_data` without filling gaps with zeros.
    - Wired `DigitalTwinApp.extract_temperature_features` in `backend/src/digital_twin/app/wiring.py`, preserving tenant isolation, session token validation, and machine inspection permissions before reading telemetry history.
    - Verified with 10 unit tests (`tests/test_temperature_features.py`):
      1. Full coverage (10/10 slots occupied, 100% coverage) calculates median Celsius across all 10 slots.
      2. Exactly 80% coverage (8/10 slots occupied) calculates median Celsius from the 8 occupied slots without filling gaps with zeros.
      3. Below 80% coverage (7/10 slots occupied, 70% coverage) reports `insufficient_data` without zero filling.
      4. Several readings in one slot (burst delivery of 4 readings in slot 0 + 6 other slots = 10 total readings in 7 slots) confirms bursts cannot inflate slot coverage (70% < 80% -> `insufficient_data`).
      5. Several readings in one slot with >= 80% coverage deterministically selects the earliest reading.
      6. Empty window reports `insufficient_data` (0/10 slots, 0% coverage).
      7. Wiring access checks and session gating: omitted session returns `None` and never reads telemetry (verified via spy); foreign session denied; invalid token denied; authorized empty window reports `insufficient_data`.
      8. Authorized window containing foreign machine reference is rejected (`None`).
      9. Custom reporting interval (2.0s) and duration (20s) produces 10 expected slots and correct median.
      10. Regression test: 2.4-second window with 1.0s interval counts 3 expected slots; readings at 0s, 1s, 2s (values 50, 60, 70 °C) yield 3 valid slots, coverage 1.0, and median 60.0 °C; omitting final reading gives 2/3 slots (66.7%) and reports `insufficient_data` at 80% pilot minimum.
  - **Checkpoint 05C**: Versioned healthy baseline candidate fitting, median/MAD calculation, and independent episode enforcement (`digital_twin.features.anomaly_detection.baselines`, `digital_twin.features.anomaly_detection`, `digital_twin.app.wiring`, `tests/test_baseline_candidate.py`). Enforces Document 010 §§4.2 and 5 and Document 032 Stage 05:
    - Implemented `BaselineCandidate`, `CandidateWindowRecord`, and `fit_temperature_baseline_candidate` under `backend/src/digital_twin/features/anomaly_detection/baselines.py`.
    - Fits a versioned baseline candidate from median Celsius values of explicitly reviewed healthy windows pinned to one machine, operating regime, and compatible channel profile.
    - Accurately computes and records baseline median and median absolute deviation (MAD: `median(|x - median(X)|)`).
    - Records training window IDs (`training_window_ids`), training episode IDs (`training_episode_ids`), window count, and episode count.
    - Strictly excludes fault windows, unreviewed windows, insufficient-data windows, and incompatible regime/machine/channel/profile windows.
    - Checks configurable minimum independent episodes (`min_episodes`, default 3); multiple windows from the same episode count as only one episode toward that minimum. Rejects insufficient independent episodes with `ValueError`.
    - Verifies that each eligible temperature summary matches the machine and channel claimed by its training record, rejecting mismatched summaries with `ValueError`.
    - Excludes non-finite median values (`nan`, `inf`) from baseline fitting.
    - Rejects duplicate eligible window IDs before fitting with `ValueError` so one window cannot influence the statistics twice.
    - Preserves candidate status (`status="candidate"`, `is_candidate=True`) awaiting review before activation or scoring.
    - Wired `DigitalTwinApp.fit_temperature_baseline_candidate` in `wiring.py` with session and tenant permission verification.
    - Verified with 9 unit tests (`tests/test_baseline_candidate.py`):
      1. Known median and MAD calculated accurately on 3 independent episodes.
      2. Rejection when there are too few independent episodes (`ValueError`).
      3. Multiple windows from the same episode count as only one episode toward `min_episodes` (`ValueError`).
      4. Multiple windows per episode are all included in median/MAD calculations when `min_episodes` is met.
      5. Strict exclusion of ineligible windows (fault, unreviewed, insufficient-data, incompatible regime, incompatible machine, incompatible profile, incompatible channel, non-finite medians).
      6. Wiring access checks and session gating on `DigitalTwinApp.fit_temperature_baseline_candidate`.
      7. Regression test: mismatched summary machine or channel rejected with `ValueError`.
      8. Regression test: duplicate eligible window ID rejected with `ValueError`.
      9. Duplicate ineligible window IDs safely ignored without rejection.
  - **Checkpoint 05D**: Internal temperature scorer, normalized robust statistical deviation, context isolation, and baseline statistics validation (`digital_twin.features.anomaly_detection.scoring`, `digital_twin.features.anomaly_detection`, `digital_twin.app.wiring`, `tests/test_temperature_scorer.py`). Enforces Document 010 §4.2 and Document 032 Stage 05:
    - Implemented `TemperatureScoreResult`, `score_temperature_window`, and `DEFAULT_SCALE_FLOOR` (0.5) under `backend/src/digital_twin/features/anomaly_detection/scoring.py`.
    - Given an eligible window summary and explicit baseline fixture, computes normalized score:
      $$\text{score} = \frac{|\text{median\_celsius} - \text{baseline.median}|}{\max(\text{baseline.mad}, \text{scale\_floor})}$$
    - Requires a finite, positive scale floor (`scale_floor > 0` and `math.isfinite(scale_floor)`), raising `ValueError` on non-numeric, bool, non-finite, or non-positive values.
    - Requires target operating regime and profile version: returns `unscored` with a clear reason if either is missing or blank (`None`, empty, or whitespace-only), and never fills missing target context from the baseline.
    - Observation reference profile verification: if the window contains observation references, verifies that their stored profile versions agree with the supplied target profile, returning `unscored` if any reference conflicts or lacks a profile version.
    - Baseline statistics validation: returns `unscored` for a non-finite baseline median (`NaN`, `Inf`, `-Inf`), a non-finite MAD, or a negative MAD (`mad < 0`). Preserves zero-MAD scale-floor behavior (`mad == 0.0` uses positive scale floor).
    - Preserves directional information (`direction = "above" | "below" | "equal"`, `signed_score`).
    - Records baseline version, baseline ID, window bounds, machine ID, channel, operating regime, and profile version with the result.
    - Returns an inspectable unscored result (`status="unscored"`, `score=None`, `reason=...`) for unusable evidence (insufficient data, non-finite median) or mismatched machine ID, operating regime, profile version, or channel.
    - Wired `DigitalTwinApp.score_temperature_window` in `backend/src/digital_twin/app/wiring.py` with session authorization and machine inspection permissions.
    - Verified with 20 unit tests (`tests/test_temperature_scorer.py`):
      1. Known score with window median strictly above baseline median (score 2.5, direction 'above').
      2. Known score with window median below baseline median (score 1.5, direction 'below', signed_score -1.5).
      3. Known score with window median equal to baseline median (score 0.0, direction 'equal').
      4. Zero MAD baseline uses scale floor, preventing division by zero and returning finite score.
      5. Scale floor validation: rejects non-positive, non-finite, or non-numeric scale floors with `ValueError`.
      6. Missing or blank target operating regime returns `unscored` and is never filled from baseline.
      7. Missing or blank target profile version returns `unscored` and is never filled from baseline.
      8. Conflicting observation reference profile version returns `unscored` with clear reason.
      9. Observation reference with missing profile version returns `unscored`.
      10. Matching observation reference profile versions score successfully.
      11. Non-finite baseline median (NaN, Inf, -Inf) returns `unscored`.
      12. Non-finite baseline MAD (NaN, Inf, -Inf) returns `unscored`.
      13. Negative baseline MAD returns `unscored`.
      14. Unusable evidence: insufficient data reports unscored result preserving baseline version and window bounds.
      15. Unusable evidence: non-finite median (NaN) reports unscored result.
      16. Incompatible machine ID reports unscored result with machine mismatch reason.
      17. Incompatible operating regime reports unscored result with regime mismatch reason.
      18. Incompatible profile version reports unscored result with profile mismatch reason.
      19. Incompatible channel reports unscored result with channel mismatch reason.
      20. Application wiring: session token validation, machine inspection gating, and missing context validation.
  - **Checkpoint 05E**: Versioned single-score temperature anomaly classification policy (`digital_twin.features.anomaly_detection.policies`, `digital_twin.features.anomaly_detection`, `digital_twin.app.wiring`, `tests/test_temperature_policy.py`). Enforces Document 010 §§4.2 & 4.4 and Document 032 Stage 05:
    - Implemented `PolicyDecision`, `TemperaturePolicyClassification`, and `TemperatureThresholdPolicy` under `backend/src/digital_twin/features/anomaly_detection/policies.py`.
    - Evaluates one `TemperatureScoreResult` against a configured versioned threshold policy, classifying the outcome as:
      - `above_threshold` if `score > threshold`
      - `at_or_below_threshold` if `score <= threshold`
      - `unscored` if `score_result.status != "scored"`, score is missing (`None`), or score is non-finite (`NaN`, `Inf`)
    - Requires a finite, positive configured threshold (`threshold > 0` and `math.isfinite(threshold)`), raising `ValueError` on non-numeric, bool, non-finite, or non-positive values.
    - Preserves score, threshold, baseline version, window bounds, machine ID, baseline ID, policy version, and reason when unscored.
    - Synthetic test threshold explicitly documented and labeled as a test-only setting (not a calibrated production value).
    - Wired `DigitalTwinApp.classify_temperature_score` in `backend/src/digital_twin/app/wiring.py` with session authorization and machine inspection permissions.
    - Verified with 9 unit tests (`tests/test_temperature_policy.py`):
      1. Score strictly below threshold classified as `at_or_below_threshold`.
      2. Score exactly equal to threshold classified as `at_or_below_threshold`.
      3. Score strictly above threshold classified as `above_threshold`.
      4. Unscored window result classified as `unscored`, preserving baseline version, window bounds, and explanation reason.
      5. Non-finite score values (NaN, Inf, -Inf) classified as `unscored`.
      6. Invalid thresholds (0.0, negative, NaN, Inf, non-numeric, bool, None) rejected with `ValueError`.
      7. Empty policy metadata (policy_id, version) rejected with `ValueError`.
      8. End-to-end integration: window summary -> scorer -> policy classification across normal, overheating, and insufficient-data windows.
      9. Application wiring: session token validation and machine inspection permissions.
  - **Checkpoint 05F**: Consecutive-window incident tracking, UTC window normalization, and ordering validation (`digital_twin.features.anomaly_detection.incidents`, `digital_twin.features.anomaly_detection`, `tests/test_temperature_incidents.py`). Enforces Document 010 §4.4 and Document 032 Stage 05:
    - Implemented `TemperatureIncident` and `TemperatureIncidentTracker` under `backend/src/digital_twin/features/anomaly_detection/incidents.py`.
    - Trigger rule: opens an incident after two consecutive scores strictly above threshold (`score > threshold`).
    - Clear rule: clears an open incident after two consecutive scores strictly below threshold (`score < threshold`).
    - Streak breaks: a score equal to threshold (`score == threshold`), a missing window, or an unscored window breaks the streak.
    - Persistence: an open incident stays open until the clear rule is met.
    - Provenance: accurately records the first qualifying window (candidate onset), confirmation window (confirmed trigger), and closing window (clear trigger).
    - UTC Normalization & Ordering: parses window bounds and normalizes them to UTC before checking for duplicates. Ignores duplicate (e.g. `16:00Z` vs `21:30+05:30`), invalid, or out-of-order windows without changing streaks, incident state, or the last accepted window.
    - Gap Detection: preserves temporal gap detection for genuinely newer windows.
    - Kept internal: stops before connecting incidents to diagnostic jobs or live telemetry.
    - Verified with 15 unit tests (`tests/test_temperature_incidents.py`):
      1. Normal opening: opens after two consecutive scores strictly above threshold.
      2. Normal clearing: clears after two consecutive scores strictly below threshold.
      3. Equal-to-threshold score breaks opening streak.
      4. Equal-to-threshold score breaks clearing streak (incident stays open).
      5. Unscored window breaks opening streak.
      6. Unscored window breaks clearing streak (incident stays open).
      7. Missing window breaks opening and clearing streaks.
      8. Stride gap automatically breaks opening streak.
      9. Duplicate window cannot advance opening streak.
      10. Duplicate window cannot advance clearing streak.
      11. Accepts `TemperaturePolicyClassification` objects seamlessly.
      12. Rejects invalid, non-positive, or missing thresholds with `ValueError`.
      13. Regression test: timezone-normalized duplicate window (`16:00Z` and `21:30+05:30`) cannot advance opening or clearing streak.
      14. Regression test: older window delivered after a newer one cannot advance opening or clearing streak.
      15. Invalid window bounds ignored without changing streaks.
  - **Checkpoint 05G**: Paired healthy and FLT-001 overheating replay integration over the full Stage 05 pipeline (`tests/test_paired_replay_pipeline.py`). Enforces Document 010 §§3–4.4 and Document 032 Stage 05:
    - Ingested paired 30-second healthy and FLT-001 overheating replay streams in strictly separate run scopes (`replay-healthy` and `replay-flt001`).
    - Fed stored telemetry through the complete Stage 05 processing chain:
      1. Evidence-window capture with clock-stamped cutoff receipt filtering (`DigitalTwinApp.build_evidence_window`).
      2. Coverage calculation and median feature extraction (`DigitalTwinApp.extract_temperature_features`).
      3. Robust statistical scoring against an explicit baseline candidate (`DigitalTwinApp.score_temperature_window`).
      4. Policy threshold classification (`DigitalTwinApp.classify_temperature_score`) using a documented synthetic test threshold (3.0).
      5. Consecutive-window incident tracking (`TemperatureIncidentTracker`).
    - Applied documented pilot windowing settings: 10-second duration, 2-second stride, and 2-second arrival allowance.
    - Advanced controllable test clock dynamically as readings arrived (50 ms arrival latency) and prior to window cutoffs, respecting physical receipt constraints.
    - Verified:
      1. Live twin state seeded before replay remained 100% identical and isolated before, during, and after replay execution across both scopes.
      2. Healthy replay stream evaluated across all 11 windows: all scores remained within baseline limits ($\le 3.0$), and the tracker stayed closed with zero incidents opened.
      3. Overheating replay stream evaluated across all 11 windows: opened an incident after exactly two qualifying windows exceeding threshold 3.0:
         - First qualifying window: `2026-11-24T16:00:08Z` to `2026-11-24T16:00:18Z` (median = 65.70 °C, score = 3.20 > 3.0).
         - Confirmation window: `2026-11-24T16:00:10Z` to `2026-11-24T16:00:20Z` (median = 68.30 °C, score = 5.80 > 3.0).
         - Active incident state confirmed `open` with closing window `None`.
    - Stopped for review before tuning thresholds, activating a baseline, or connecting diagnostic jobs.
  - **Checkpoint 05H**: Baseline candidate fitting from distinct healthy training episodes (`tests/test_training_baseline_fitting.py`). Enforces Document 010 §5 and Document 032 Stage 05:
    - Generated 3 distinct healthy training episodes in separate replay scopes:
      - Episode 1: `ep-train-01`, scope `replay-train-ep01`, seed 101, base temperature 61.8 °C.
      - Episode 2: `ep-train-02`, scope `replay-train-ep02`, seed 202, base temperature 62.5 °C.
      - Episode 3: `ep-train-03`, scope `replay-train-ep03`, seed 303, base temperature 63.2 °C.
    - Verified strict scope isolation: training replay scopes are independent of the 05G comparison (`replay-healthy`, `replay-flt001`) and held-out evaluation scopes (`replay-heldout-*`).
    - Captured one sufficiently covered temperature window per episode (10s duration, coverage = 1.0, 10 valid slots):
      - `win-train-ep01`: median = 62.30 °C.
      - `win-train-ep02`: median = 62.95 °C.
      - `win-train-ep03`: median = 63.70 °C.
    - Wrapped in `CandidateWindowRecord` with explicit healthy review records (`health_status="healthy"`, `review_status="reviewed"`).
    - Demonstrated and verified filtering of excluded candidate windows:
      - `win-ex-fault-01`: Fault window (`health_status="FLT-001"`) strictly excluded.
      - `win-ex-unreviewed-01`: Unreviewed window (`review_status="unreviewed"`) strictly excluded.
      - `win-ex-insufficient-01`: Insufficient data window (`coverage=0.4 < 0.8`) strictly excluded.
      - `win-ex-regime-01`: Incompatible regime (`operating_regime="transient_startup"`) strictly excluded.
    - Verified fitted baseline candidate values against actual extracted summaries:
      - Baseline median: 62.95 °C (median of `[62.30, 62.95, 63.70]`).
      - Baseline MAD: 0.65 °C (median of deviations `[0.65, 0.00, 0.75]`).
      - Training window references: `("win-train-ep01", "win-train-ep02", "win-train-ep03")` (all 4 excluded windows absent).
      - Training episode references: `("ep-train-01", "ep-train-02", "ep-train-03")`.
      - Window count: 3, episode count: 3, status: `candidate`.
    - Tested rejection when fewer than the required independent training episodes are provided (`min_episodes=3`).
    - Verified 05G regression fixture (`tests/test_paired_replay_pipeline.py`) remains fixed, passing cleanly without modification.
    - Stopped for review before threshold tuning or baseline candidate activation.
  - **Checkpoint 05I**: Threshold tuning and development episode evaluation (`tests/test_threshold_tuning_evaluation.py`). Enforces Document 010 §§4.2 & 7 and Document 032 Stage 05:
    - Held fixed the 05H baseline candidate fixture (`median = 62.95 °C`, `MAD = 0.65 °C`, `scale_floor = 0.5 °C`).
    - Evaluated 5 development episodes across separate replay scopes, strictly separate from training (`replay-train-*`), 05G comparison (`replay-healthy`, `replay-flt001`), and held-out evaluation (`replay-heldout-*`):
      - `ep-dev-h1` (`replay-dev-h1`): Healthy nominal stream (seed 401, base temp 62.5 °C).
      - `ep-dev-h2` (`replay-dev-h2`): Healthy ambient shift stream (seed 402, base temp 62.8 °C).
      - `ep-dev-o1` (`replay-dev-o1`): Rapid overheating (seed 501, onset at 10.0s, +25.0 °C rise).
      - `ep-dev-o2` (`replay-dev-o2`): Moderate overheating (seed 502, onset at 14.0s, +18.0 °C rise).
      - `ep-dev-drop` (`replay-dev-drop`): Telemetry outage (seed 403, 12s drop) generating 8 unscored windows.
    - Recorded candidate thresholds $T \in [2.0, 2.5, 3.0, 3.5, 4.0, 5.0]$ and the multi-objective selection rule before comparison:
      1. Primary constraint: 0 false incidents on non-fault development episodes.
      2. Secondary constraint: 100% recall (0 missed overheating episodes).
      3. Optimization: Maximize noise margin over healthy variation while minimizing confirmation delay.
    - Evaluated every candidate threshold under the exact same pilot windowing (10s duration, 2s stride, 2s cutoff allowance) and consecutive 2-window incident tracker:
      - All candidates achieved 0 false incidents on healthy/dropout episodes (0/3).
      - All candidates achieved 100% recall on overheating episodes (2/2 detected, 0 missed).
      - Unscored windows count = 8 (invariant to threshold, correctly breaking streaks).
      - Confirmation delays (measured from fault onset to confirming window cutoff):
        - $T \in [2.0, 3.5]$: Average delay 12.0s (Ep1: 12.0s, Ep2: 12.0s).
        - $T = 4.0$: Average delay 13.0s (Ep1: 12.0s, Ep2: 14.0s).
        - $T = 5.0$: Average delay 14.0s (Ep1: 14.0s, Ep2: 14.0s).
    - Recommended pilot threshold: **3.0** (or 3.5).
      - Trade-off analysis: Maximum healthy development score reached 1.31 under ambient shifts. Threshold 3.0 provides +1.69 noise margin ($>2.5 \times \text{MAD}$) against false alerts while preserving the minimum confirmation delay of 12.0s. Thresholds $< 3.0$ offer zero latency improvement while narrowing noise margins; thresholds $> 3.5$ increase detection delay for moderate overheating by 2s without reducing false alarms.
    - Preserved 05G (`tests/test_paired_replay_pipeline.py`) and 05H (`tests/test_training_baseline_fitting.py`) regression fixtures fixed and 100% passing.
    - Stopped for review before activating a baseline or connecting live telemetry.
  - **Checkpoint 05J**: Baseline candidate storage, review, activation, and historical retention (`tests/test_baseline_review_activation.py`). Enforces Document 008 §6, Document 010 §5, and Document 032 Stage 05:
    - Implemented `TestOnlyInMemoryBaselineRepository` in `digital_twin/features/anomaly_detection/baselines.py`:
      - Stores versioned baseline records indexed by `(baseline_id, version)`.
      - Enforces that every newly saved candidate starts unreviewed (`review_status="unreviewed"`, with empty reviewer identity, timestamp, and rationale), sanitizing any pre-approved or activated fields.
      - Tracks active reference pointer indexed by `(machine_id, operating_regime, channel, profile_version)`.
      - Archives prior active version as `status="retired"` upon activation, preserving all original median, MAD, timestamps, and references.
      - Maintains complete activation history log.
    - Integrated application workflow methods in `DigitalTwinApp` (`backend/src/digital_twin/app/wiring.py`):
      - `fit_temperature_baseline_candidate(..., save=True)`: keeps candidate creation and storage together in the internal fitting workflow, using reviewed training records assembled by trusted project code. Removed any application method accepting an arbitrary `BaselineCandidate` object.
      - `review_baseline_candidate`: enforces that the reviewer is an authorized caller in the machine's organization (`can_inspect_machine`), recording `reviewer_user_id`, `reviewed_at`, and `review_rationale`. Supports `approved` and `rejected` decisions.
      - `activate_baseline`: activates an approved candidate by baseline ID and version. Requires candidate to be in `approved` review status. Archives previous active baseline (transitioned to `retired`) and links `previous_version` on the new active baseline without rewriting or mutating older records.
      - `get_active_baseline`, `get_baseline_version`, `list_baseline_history`: retrieve active and historical baseline versions under tenant authorization boundaries.
    - Verified with 8 comprehensive unit/integration tests in `tests/test_baseline_review_activation.py`:
      1. Complete internal fitter-to-save-to-review-to-activate path: preserves fitted statistics (`median`, `mad`, `scale_floor`) and training references (`training_window_ids`, `training_episode_ids`) without corruption or alteration across all transitions.
      2. Duplicate baseline version rejection: fitting and saving duplicate `(baseline_id, version)` raises `ValueError`.
      3. Unreviewed candidate cannot activate (raises `ValueError` with clear requirement for prior approval).
      4. Rejected candidate cannot activate (raises `ValueError`).
      5. Foreign caller (from another organization) cannot review or activate candidate (denied with `None`, leaving candidate unchanged).
      6. Approved version activates cleanly and archives prior active version as `retired`, preserving original median, MAD, timestamps, and references without rewriting older records.
      7. Invalid review arguments (invalid decision, empty rationale, reviewing active/retired baseline) raise `ValueError`.
      8. Regression test: synthetic fixtures inside test setup with pre-approved flags cannot bypass review or become active (starts `unreviewed` upon save; attempting activation raises `ValueError`).
    - Preserved 05G–05I regression fixtures fixed and 100% passing.
    - Stopped for review before connecting the active baseline to live telemetry or diagnostic jobs.
  - **Checkpoint 05K**: On-demand live temperature window scoring (`DigitalTwinApp.score_live_temperature_window`, `tests/test_live_temperature_scoring.py`). Enforces Document 008 §§2, 5, 6, Document 010 §§4.2, 5, and Document 032 Stage 05:
    - Internal, on-demand application operation that scores a live temperature window.
    - Resolves caller session and verifies machine inspection permission (`can_inspect_machine`) before reading baseline storage or telemetry history. Cross-tenant callers, missing tokens, invalid/expired tokens, and unknown machines return `None` immediately with zero access granted.
    - Uses the exact same sensor profile version for active baseline lookup, coverage calculation, and observation compatibility.
    - If the requested profile version's configuration is unavailable, returns an explicit unscored result (`TemperatureScoreResult(status="unscored")`) with `baseline_id=None` and `baseline_version=None`.
    - Resolves approved active baseline reference from storage for the same machine, temperature channel, operating regime, and compatible profile version.
    - Returns an explicit unscored result (`TemperatureScoreResult(status="unscored")`) with `baseline_id=None` and `baseline_version=None` when no compatible active baseline exists in storage.
    - Builds the evidence window from stored `live` observations using existing time bounds and receipt cutoff (`cutoff_time`, defaulting to `end_time` if omitted). Observations in replay scopes are strictly excluded (`run_scope="live"`).
    - Reuses the existing feature extractor (`extract_temperature_window_features`) and scorer (`score_temperature_window`), passing the active baseline's recorded scale floor (`scale_floor=active_baseline.scale_floor`).
    - When evidence is unusable or coverage is below the required pilot minimum (e.g. 0.8), returns an explicit unscored result with the active baseline ID and version.
    - When scoring succeeds, returns a scored `TemperatureScoreResult` with the active baseline ID and version used, normalized score, direction, median, and scale floor.
    - Keeps baseline objects and precomputed summaries out of the operation's inputs.
    - Enforces used sensor profile version immutability and observation-resolution preservation: once a profile version has been used by a machine's stored observations, the configuration that version resolves to for that machine is preserved. Allows identical global profile re-registration when a machine has used a different machine-specific configuration under the same version. Rejects a registration if it would change the configuration resolved by any stored observation, while preserving existing checks for conflicting machine overrides and keeping rejected registrations completely free of state changes.
    - Verified with 10 comprehensive unit/integration tests in `tests/test_live_temperature_scoring.py`:
      1. Authorized live temperature scoring with active baseline and sufficient data.
      2. Replacement baseline becoming the active version used on the subsequent call.
      3. Unreviewed candidate being unavailable for scoring (unscored when no active baseline; stays on previous active baseline when candidate is unreviewed).
      4. Insufficient coverage returning an explicit unscored result with active baseline ID/version.
      5. Replay isolation: replay scope readings are completely excluded from the live evidence window.
      6. Cross-tenant denial before baseline or telemetry access.
      7. Regression test for profile version consistency and historical coverage: with approved `1.0.0` baseline and five `1.0.0` readings in a 10s window, registering a genuinely new version `2.0.0` (2s interval) leaves a request for `1.0.0` returning `unscored`; verifies historical `1.0.0` profile's 1s interval yields 50% coverage, and unavailable requested versions return explicit `unscored`.
      8. Regression test (Path 1): replacing a machine-specific profile version used by observations with a conflicting configuration is rejected (`ValueError`), lookups remain intact, five readings in a 10s window still yield 50% coverage under the original 1.0s profile and remain unscored, and identical re-registration is allowed.
      9. Regression test (Path 2): adding a machine-specific override of a previously used global profile version with a conflicting configuration is rejected (`ValueError`), lookups remain intact, five readings in a 10s window still yield 50% coverage under the original 1.0s profile and remain unscored, and identical override is allowed.
      10. Regression test: allow identical global profile re-registration when a machine has used a different machine-specific configuration under the same version; verifies that re-registering the unchanged global profile succeeds, the machine's historical and active lookups still return its machine override, global lookups return the global profile, and attempting to register a conflicting global profile when another machine relies on the global version is rejected with `ValueError` leaving state completely free of changes.
    - Preserved 05C, 05G, 05H, 05I, and 05J regression fixtures fixed and 100% passing.
- **Stage 06 verified with test-only in-memory storage:**
  - **Checkpoint 06A**: Queued diagnostic investigation job creation (`digital_twin.features.investigations`, `InvestigationService`, `DigitalTwinApp.create_investigation_job`, `DigitalTwinApp.get_investigation_job`, `tests/test_investigation_jobs.py`). Enforces Document 009 §§3–4, 6 and Document 032 Stage 06:
    - Internal, on-demand application operation that creates a queued investigation job from an authorized, backend-verified evidence window.
    - Enforces session validation and machine inspection permission (`can_inspect_machine`) strictly before accessing evidence, telemetry, or job storage (returns `None` on denial, zero evidence or storage access).
    - Derives tenant and machine ownership directly from stored machine asset records (`machine.tenant_id`, `machine.machine_id`).
    - Reconstructs backend-verified evidence window from stored observations (`twins.build_evidence_window`) and strictly validates caller window references against backend records (checks machine, run scope, channel, observation time bounds, and receipt cutoff).
    - Derives source provenance (`source_provenance`) and profile metadata (`profile_version`) from backend-verified stored observations; rejects conflicting caller metadata with `ValueError`.
    - Derives configuration version from verified evidence and strictly rejects any supplied configuration version that disagrees (`ValueError`); leaves configuration version unset (`None`) for empty or mixed-profile evidence.
    - When a baseline candidate is supplied, requires its profile version to match the verified evidence, and requires prior approval and activation; allows compatible retired baseline versions for historical jobs.
    - Rejects invalid evidence, mismatched configurations, unverified baselines, unapproved baselines, and inactive baselines before writing a job or an idempotency entry (repo remains with zero jobs and zero idempotency mappings).
    - Implements pre-evidence tenant-scoped idempotency (`InvestigationJobRequestInputs`, `InvestigationService.resolve_idempotent_job`): checks `(tenant_id, idempotency_key)` strictly after session/machine authorization and before rebuilding evidence from telemetry. An identical retry matching the original accepted inputs returns the original job, creation timestamp, and frozen snapshot even if additional eligible readings arrive before the receipt cutoff; changed inputs under the same key raise `ValueError` without altering the original job; new jobs retain full evidence and version validation.
    - Confirms evidence snapshot stability: subsequent telemetry arrivals (later readings or readings received after cutoff) leave the job's stored evidence snapshot completely unchanged.
    - Uses test-only in-memory repository (`TestOnlyInMemoryInvestigationRepository`) with persistent PostgreSQL storage recorded as pending.
    - Verified with 15 focused unit/integration/regression tests in `tests/test_investigation_jobs.py`:
      1. Authorized job creation and snapshot verification with approved baseline and verified profile.
      2. Cross-tenant denial before accessing evidence or job storage (zero records created upon denial).
      3. Identical retry returning the same logical job.
      4. Conflicting retry rejected with `ValueError` without altering the original job.
      5. Evidence snapshot stability after later telemetry arrivals.
      6. Invalid evidence rejected before writing a job or an idempotency entry (fabricated references, out-of-bounds references, post-cutoff references, inverted bounds, unverified baseline ID, foreign machine baseline, channel-mismatched baseline, unverified configuration version, conflicting provenance, and conflicting profile version).
      7. Metadata derived from stored records (provenance, profile version, configuration version, and baseline records).
      8. Authorization before evidence access: spies on telemetry observation access and verifies zero evidence calls on unauthenticated, invalid, foreign, or unknown-machine calls, and verified call on authorized creation.
      9. Regression: registered but mismatched configuration version rejected (`ValueError`), leaving storage and idempotency index unchanged.
      10. Regression: same-machine and same-channel baseline with a mismatched profile rejected (`ValueError`), leaving storage and idempotency index unchanged.
      11. Regression: unreviewed baseline rejected (`ValueError`), leaving storage and idempotency index unchanged.
      12. Regression: approved but unactivated baseline rejected (`ValueError`), leaving storage and idempotency index unchanged.
      13. Regression: compatible retired baseline allowed for historical jobs.
      14. Regression: empty or mixed-profile evidence leaves configuration version unset, and rejects disagreeing supplied versions.
      15. Regression: identical retry succeeds after a new eligible reading arrives before the receipt cutoff (returns original job, `created_at`, and frozen 2-reading snapshot without rebuilding evidence), while changed inputs under the same key reject and new keys run full validation (`python -m unittest tests/test_investigation_jobs.py -v` -> 15 passed).
  - **Checkpoint 06B**: Worker job claiming, attempt tracking, lease expiration, timeout handling, retry safety, and single usable result commitment (`digital_twin.features.investigations.worker`, `InvestigationWorker`, `InvestigationAttempt`, `InvestigationResult`, `DeterministicSubstituteExecutor`, `DigitalTwinApp.list_investigation_attempts`, `DigitalTwinApp.get_investigation_result`, `DigitalTwinApp.retry_investigation_job`, `tests/test_investigation_worker.py`). Enforces Document 006 FR-17–18, Document 009 §§1, 6–7, and Document 032 Stage 06:
    - Atomic job claiming (`claim_next_job`) creates sequential `InvestigationAttempt` records with lease expiration (`lease_expires_at`).
    - Current-attempt fencing token (`job.current_attempt_id`) and single-result uniqueness (`job.usable_result_id`) reject stale/expired-lease commits (`ValueError`) without creating duplicate findings.
    - Diagnostic timeouts mark the active attempt `timed_out`, support bounded retry (`queued`), preserve prior attempts and frozen snapshot, and leave live telemetry ingestion, `get_twin_state`, and `build_evidence_window` completely usable during and after timeouts.
    - Retry exhaustion transitions job to `failed`, permitting explicit authorized `retry_investigation_job` without erasing prior attempt history.
    - Enforces cross-tenant/session authorization (`None` on denial) on attempt history, usable results, and retries.
    - Verified with 5 focused tests in `tests/test_investigation_worker.py` (`python -m unittest tests/test_investigation_worker.py -v` -> 5 passed).
  - **Checkpoint 06C**: Tenant-scoped local knowledge retrieval (`digital_twin.features.knowledge`, `KnowledgeService`, `DocumentRevision`, `DocumentPassage`, `LocalCaseRecord`, `IndexRevision`, `ResolvedCitation`, `tests/test_local_knowledge_retrieval.py`). Enforces Document 006 FR-07–08, FR-10, Document 011 §§2–6, 8, and Document 032 Stage 06:
    - Manages versioned maintenance document revisions (`draft` -> `approved` -> `retired`), addressable hashed passages, and versioned local experience cases (`draft` -> `validated` -> `retired`).
    - Lexical + metadata matching with stable deterministic tie-breaks and per-document deduplication.
    - Hard tenant isolation, distinct-incident / replay-family exclusions, and evaluator label blocking (`held_out_label:`, `ground_truth_label:`, `evaluator_answer:` rejected).
    - Authoritative revalidation keeps draft/unresolved/retired material out of retrieval even if present in an earlier index revision, and `InvestigationWorker` revalidates citations before committing the single usable result.
    - Authoritative citation resolution (`DigitalTwinApp.resolve_citation`) handles `obs:`, `doc:`, and `lcase:` references under active permissions and retired metadata rules without leaking foreign titles or content.
    - Verified with 3 focused tests in `tests/test_local_knowledge_retrieval.py` (`python -m unittest tests/test_local_knowledge_retrieval.py -v` -> 3 passed).
- **PostgreSQL Persistence Verified (local PostgreSQL 18.6 on WSL2 `127.0.0.1:5432`, dedicated test DB `digital_twin_test`):**
  - Configuration & connection/transaction layer (`digital_twin.app.config`, `digital_twin.app.db.PostgresDatabase`, `digital_twin.app.migrations`, `.env.example`, `backend/requirements.txt` with `psycopg[binary]==3.3.10`): reads DB DSNs from env / gitignored `.env`, masks secrets from logs, provides SAVEPOINT-nested atomic cross-feature transactions, and runs idempotent ordered SQL migrations (`migrations/001_identity_and_assets.sql` .. `004_investigations_and_knowledge.sql`).
  - PostgreSQL repository implementations across all Stage 01–06 features (`PostgresIdentityRepository` with PBKDF2-HMAC-SHA256 user credential hashing and SHA-256 session/source credential hashing, `PostgresAssetRepository`, `PostgresTelemetryRepository` with historical profile preservation, `PostgresTwinRepository`, `PostgresBaselineRepository` with partial unique single-active constraint and transactional activation history, `PostgresInvestigationRepository` with `FOR UPDATE SKIP LOCKED` claiming and single-result-per-job constraint, `PostgresKnowledgeRepository`). In-memory repositories remain clearly marked `TestOnlyInMemory*`.
  - Verified with 4 integration tests in `tests/test_postgres_persistence.py` against `digital_twin_test`:
    1. Repeatable clean DB setup & idempotent migration execution (`001`–`005`), plus zero `TestOnlyInMemory*` usage when Postgres-backed.
    2. Full process restart retention across separate `DigitalTwinApp.from_database_url(...)` instances (users, capabilities, salted credentials, sessions, machines, bindings, live/replay twin states, active & retired baselines, idempotent job snapshots, worker results, documents/passages, Stage 07 structured diagnoses, append-only engineer reviews, intervention outcomes, and validated local cases) plus secrets-not-in-plaintext verification and tenant isolation.
    3. Real concurrent PostgreSQL worker claiming (4 threads via `SKIP LOCKED`) and concurrent idempotency creation race on `UNIQUE (tenant_id, idempotency_key)` yielding 1 logical job.
    4. Atomic multi-record transaction rollback on simulated mid-transaction crash during observation ingest+twin projection and source bind+credential provisioning.
  - Note: PostgreSQL 18.6 runs inside WSL2 Ubuntu listening on `127.0.0.1:5432`; keep a WSL process active (or Windows PostgreSQL service) while connecting from Windows Python. Run: `$env:PYTHONPATH = "backend/src"; python -m unittest tests/test_postgres_persistence.py -v` -> 4 passed.
- **Stage 07 Checkpoint 07A verified (in-memory + PostgreSQL migration 005):**
  - System C structured diagnosis and strict citation verification (`digital_twin.features.diagnosis`, `StructuredDiagnosis`, `DiagnosisHypothesis`, `ActionRecommendation`, `EvidenceLedgerItem`, `DeterministicSystemCReasoner`, `DiagnosisService`, `PostgresDiagnosisRepository`, `migrations/005_diagnosis_and_case_review.sql`). Enforces Document 006 FR-07–08, FR-17, Document 009 §§5–7, Document 012 §§2–4, and Document 020 VT-05:
    - Generates bounded structured root-cause hypotheses, uncertainty (`low`, `medium`, `high`, `unresolved`), uncertainty explanations, limitations, and safety-classified reviewable recommendations (`advisory_inspection`, `operational_check`, `preventive_action`) referencing verified ledger evidence items.
    - Explicitly discloses missing critical diagnostic signals (e.g., `bearing_spectral_feature` on aggregate RMS vibration) and refuses fabricated or cross-tenant citations (downgrades offending claims with `withheld_invalid_citation` and sets leading diagnosis unresolved when no valid evidence remains).
    - Keeps `DeterministicSystemCReasoner` marked `model_is_substitute=True` for deterministic software tests.
  - Multi-layer explanation assembly (`digital_twin.features.explanations.assemble_investigation_explanation`) separates incident context, attempts, original AI finding/uncertainty/ledger/citation audit, external assessment placeholder, and append-only engineer reviews/outcomes.
  - Append-only engineer review & validated local case promotion (`digital_twin.features.case_review`, `CaseReviewService`, `EngineerReview`, `InterventionOutcome`, `PostgresCaseReviewRepository`): enforces `"engineer"` capability RBAC (`can_review_investigation`), supports `"confirmed"`, `"corrected"`, and `"unresolved"` outcomes, preserves the original generated finding and chronological review history untouched, transitions reviewed jobs (`reviewed_confirmed` / `reviewed_corrected` / `reviewed_unresolved`), records subsequent intervention outcomes, and promotes validated versioned local cases (`LocalCaseRecord`) for future distinct incidents while excluding unresolved outcomes and same-incident leakage (VT-06).
  - HTTP routes added cleanly with `Cache-Control: no-store` and tenant isolation (`GET /v1/machines/{id}/investigations`, `GET /v1/investigations/{id}`, `POST /v1/investigations/{id}/reviews`, `POST /v1/investigations/{id}/outcomes`, `GET /v1/evidence/{id}`).
  - Verified with 4 focused tests in `tests/test_diagnosis_and_review.py` (`python -m unittest tests/test_diagnosis_and_review.py -v` -> 4 passed) and Stage 07 persistence verification in `tests/test_postgres_persistence.py`.
- **Stage 07 Checkpoint 07B verified (Engineer Review UI & Local Loopback Integration):**
  - Seeded local dev server (`digital_twin.run_local_server`) preserves Stage 03 live twin values (`rpm=1750.0`, `temperature=65.0`, `vibration=2.8`, `current=9.4`) while adding approved baseline `BASE-LATHE-01`, cooling manual passage `doc:rev-lathe-manual-1:pas-cooling-01`, seeded System C investigations (`job-seed-overheat-01`, `job-seed-vib-02`), read-only observer session `token-viewer-motorcorp`, and optional PostgreSQL mode (`--postgres` / `DIGITAL_TWIN_USE_POSTGRES=1`).
  - Built React Engineer Review feature (`web/src/features/investigation_review/`: `InvestigationReview.jsx`, `InvestigationReview.css`, `index.js`) wired into `web/src/app/App.jsx` following Modern Web Guidance accessible form & state practices: displays incident context/provenance, preserved original AI finding/uncertainty/missing-feature disclosure, clickable citation inspector (`/v1/evidence/{id}`), external assessment slot, sibling confirm/correct/unresolved review and intervention outcome forms, append-only review/outcome history, and synchronous clearing + `AbortController` cancellation on tenant/machine switch.
  - Verified with 3 Vitest unit tests (`InvestigationReview.test.jsx`) + live loopback backend integration test (`InvestigationReview.integration.test.jsx`) covering citation resolution, missing spectral disclosure, `403` RBAC viewer denial, confirm + outcome history retention, and cross-tenant masking: `cd web; npx vitest run` -> 32 passed across 7 files, and `npm run build` -> clean Vite production bundle (`dist/`).
- **Stage 08 verified (Controlled Knowledge Exchange & D1, in-memory + PostgreSQL migration 006 + React UI):**
  - Domain, service, in-memory + PostgreSQL repositories, and HTTP endpoints (`digital_twin.features.knowledge_exchange`, `migrations/006_knowledge_exchange.sql`, `PostgresExchangeRepository`, `ExchangeHttpAdapter`, `tests/test_knowledge_exchange.py`): enforces Document 006 FR-11–13, FR-17–18, NFR-01, NFR-03, Document 007 §5, Document 013 §§2–4, and Document 020 VT-07–08.
    - Allowlist sanitization (`minimize_local_case_for_sharing`) strips `tenant_id`, `machine_id`, `source_incident_id`, reviewer identity, internal notes, and private `obs:/doc:/lcase:` IDs, recording an explicit `excluded_fields` audit trail and blocking evaluator ground-truth markers.
    - Deterministic SHA-256 `preview_digest` binds exact minimized payload + audience policy to authorized `"publisher"` approval (`can_publish_case`); rejects digest mismatches (`ValueError`/HTTP 400), denies non-publishers (`PermissionError`/HTTP 403), and masks foreign tenants (`None`/HTTP 404).
    - Publishes immutable case versions (`1.0`, `2.0`, ...), supports idempotent duplicate approvals, supersedes prior versions cleanly (retaining permitted historical citations as `"retired"` for authorized recipients), enforces audience scopes (`all_participants`, `allowlist`, `private_hold`), and authoritatively excludes withdrawn publications even when stale warm caches contain old entries (VT-08).
    - Integrates ordinary lexical+metadata exchange ranking (`variant="D1"`) into `InvestigationWorker`, `DiagnosisService`, and `StructuredDiagnosis.external_assessment_json` + `scase:<id>:<ver>` citation resolution.
    - React portal (`web/src/features/knowledge_sharing/KnowledgeSharing.jsx`) wired into `App.jsx` alongside `InvestigationReview`.
    - Verified with 3 focused backend tests (`tests/test_knowledge_exchange.py` -> 3 passed), PostgreSQL 006 restart/withdrawal verification (`tests/test_postgres_persistence.py`), and 3 Vitest unit + live backend integration tests (`KnowledgeSharing.test.jsx`, `KnowledgeSharing.integration.test.jsx`).
- **Stage 09 verified (CVFKS & D2, in-memory + PostgreSQL migration 007):**
  - Domain, service, and PostgreSQL persistence (`digital_twin.features.cvfks`, `RecipientContext`, `CvfksPolicy`, `CandidatePoolSnapshot`, `CandidateDecisionRecord`, `CvfksService`, `PostgresCvfksRepository`, `migrations/007_cvfks_and_evaluation.sql`, `tests/test_cvfks_d2.py`): enforces Document 006 FR-14, FR-18, Document 013 §§5–7, and Document 020 VT-09.
    - Persists shared `CandidatePoolSnapshot` (`pool_hash`) across both D1 and D2 so paired comparisons start from the exact same authorized exchange candidate pool.
    - Executes all 5 mandatory compatibility checks in application code prior to scoring (`component_machine_support`, `measurement_semantics`, `target_evidence_availability`, `mandatory_operating_scope`, `protocol_source_constraints`), preventing high relevance scores from overriding failed mandatory criteria.
    - Computes equal-weight pilot compatibility scores $S = w_M M + w_F F + w_O O + w_E E$ ($w_M=w_F=w_O=w_E=0.25$), separates below-threshold cases from capacity omissions, and provides local fallback with explicit withholding/outage reasons.
    - Demonstrates paired D1 vs D2 divergence on real worker investigations: D2 admits compatible bearing precedents on capability-verified targets while withholding misleading near-matches that depend on unavailable `bearing_spectral_feature` on aggregate-vibration targets (where D1 causes a harmful reversal).
    - Verified with `tests/test_cvfks_d2.py` -> 2 passed, PostgreSQL migration `007` + D2 restart trace verification in `tests/test_postgres_persistence.py`, and full backend suite: 364 passing tests (`python -m unittest discover -s tests -p "test_*.py"`).
- **Stage 10 verified (Physical Source Integration & Telemetry Contract — Software Path Verified; Physical Rig Hardware Blocked):**
  - Added HTTP ingestion endpoint (`digital_twin.features.telemetry.api.TelemetryHttpAdapter`, `POST /v1/telemetry` wired in `digital_twin.app.api`) resolving source credentials strictly from HTTP headers without logging or exposing plaintext secrets.
  - Added physical gateway adapter & versioned profile contract (`hardware/motor_gateway/`: `PhysicalTelemetryGateway`, `PhysicalGatewayConfig`, `RawSensorFrame`, `profiles/pilot_rig_profile.json`, `README.md`): enforces Document 014 §§3–7 (`HW-02`..`HW-07`) with bounded FIFO disconnect buffering, overflow accounting, persistent `event_id` retry deduplication, valid zero preservation (`0.0 RPM`, `0.0 A`), explicit `missing`/`clipped`/`sensor_fault` handling, distinct `physical` vs `simulated` vs `replay` provenance, `403` wrong-machine/tenant denial, live HTTP ingestion latency `< 3.0s`, and CVFKS capability handoff (`bearing_spectral_feature` omission -> D2 withholding).
  - Physical pilot blocker documented explicitly in `hardware/motor_gateway/README.md` and `pilot_rig_profile.json`: `HW-01` physical rig assembly/emergency-stop check and `HW-08` energized reference calibration remain **blocked** pending physical motor/sensor rig procurement and lab supervisor safety approval.
  - Verified software telemetry contract with `tests/test_physical_gateway.py` -> 2 passed (`python -m unittest tests/test_physical_gateway.py -v`).
- **Stage 11 verified (Reproducible Research Evaluation, Deterministic Substitute Model):**
  - Frozen protocol (`evaluation/protocols/pilot_protocol_v1.json`, `pilot-v1.0-frozen`), blind cohort generator (`evaluation/runners/cohort_builder.py`) reusing all 6 fault scenario generators + healthy nominal/load shifts with disjoint replay families, segregated evaluator-only labels written strictly to gitignored `evaluation/labels/`, statistical runner (`evaluation/runners/runner.py`, `stats.py`, `run_all.py`), and `tests/test_evaluation_pipeline.py` (3 passed).
  - Verified full execution via `$env:PYTHONPATH = "backend/src;."; python -m evaluation.runners.run_all`:
    - **Label Isolation Audit & Pool Parity**: 0 label leaks across 24 dev + 78 held-out episodes; 18/18 dev and 60/60 held-out D1/D2 pairs verified identical starting `pool_hash` (`0` technical failures).
    - **Development Pilot (`18 fault + 6 healthy`, 54 primary runs)**: `ML_F1 = 1.0`, `C = 83.33%`, `D1 = 77.78%`, `D2 = 88.89%`.
    - **Held-Out Cohort (`60 fault + 18 healthy`, 180 primary C/D1/D2 runs across `org_eval_alpha`, `org_eval_beta`, `org_eval_gamma`)** using `DeterministicSystemCReasoner` (`model_is_substitute=True`, real LLM provider evaluation not executed):
      - **NFR-06 Anomaly Detection**: System B ML (`F1 = 0.9744`, `TP=19, FP=0, FN=1`, `0` healthy false alarms, `15.0s` median delay vs System A `20.0s`) + `10/10` FLT-005 sensor quality dropouts detected separately.
      - **NFR-07 Root-Cause & NFR-09 Federation Comparison**: `C = 78.33% (47/60)`, `D1 = 75.00% (45/60; 4 useful, 6 harmful, net -3.33 pp; misleading subgroup harmful 25.0%)`, `D2 = 85.00% (51/60; 4 useful, 0 harmful, net +6.67 pp vs C, exact McNemar p=0.125, cluster 95% CI [0.0, +16.67] pp; +10.0 pp vs D1)`.
      - **NFR-08 Traceability**: `100.0%` (`1.0`).
      - **NFR-05 Telemetry Receipt-to-Twin HTTP Latency (`n=60` loopback samples)**: `p50 = 20.084 ms`, `p95 = 42.051 ms`, `100% <= 3.0s`.
    - Raw saved outputs: `evaluation/results/{pilot_dev_results.json, held_out_results.json, held_out_runs.csv, nfr05_latency_results.json}`.
- **Stage 12 verified (Clean-Setup Acceptance, Rehearsal & Handover Documentation):**
  - Added clean-setup PostgreSQL E2E acceptance suite (`tests/acceptance/test_end_to_end_acceptance.py`): resets `digital_twin_test`, applies migrations `001`–`007`, executes HTTP telemetry replay (`OverheatingScenarioGenerator`), live anomaly alert scoring, investigation -> System C finding -> citation resolution -> `403` viewer denial -> engineer correction & outcome -> digest-bound exchange publish & withdrawal -> paired D1 vs D2 common-pool comparison -> full process restart retention verification (`1/1` passing in `5.893s`).
  - Updated all release/handover deliverables with verified metrics, startup/test/evaluation commands, and explicit blockers/deferrals: `CDT-DOC-023` (setup runbook), `CDT-DOC-024` (operator guide), `CDT-DOC-025` (demo & handover plan), `CDT-DOC-026` (testing & evaluation report), `CDT-DOC-027` (academic report), `CDT-DOC-029` (decision register), `CDT-DOC-030` (release checklist), and `README.md`.
  - **Open Blockers / Deferred Items Recorded**:
    1. **Physical Pilot (`HW-01`, `HW-08`)**: Physical motor rig procurement, supervisor assembly inspection/E-stop verification, and energized sensor calibration remain **blocked** (software gateway contract `HW-02..HW-07` verified via `tests/test_physical_gateway.py`).
    2. **Interactive Live Chrome Browser Session**: `browser` subagent could not connect to host Chrome via `chrome_devtools` MCP because `chrome://inspect/#remote-debugging` (`DevToolsActivePort`) was not active on host Chrome. All UI workflows (`MachineRegistry`, `TwinMonitor`, `InvestigationReview`, `KnowledgeSharing`, RBAC `403`, cross-tenant clearing) were verified end-to-end against live `run_local_server.py` HTTP server via Vitest + Testing Library (`35/35` tests across `9` files) plus `vite build`.
    3. **External Paid LLM Evaluation**: Stage 11 research evaluation ran with `DeterministicSystemCReasoner` (`model_is_substitute=True`); live LLM provider evaluation remains optional/pending API key & approval.
    4. **Deferred Optional Deliverables**: `DEL-012` (Interactive 3D twin), `DEL-013` (Extra maintenance reporting), and `DEL-014` (Cloud deployment) cleanly deferred per priority scope.
- **Final Verification Counts (Re-verify before closing):**
  - **Backend Test Suite**: Run `$env:PYTHONPATH = "backend/src;."; python -m unittest discover -s tests -p "test_*.py"` (`375` tests across `38` suites, including PostgreSQL 18.6 migration `008` persistence, multi-factory & telemetry history APIs, and E2E clean-setup acceptance).
  - **Frontend Test Suite & Production Build**: Run `cd web; npm test; npm run build` with seeded `run_local_server.py` (`39` tests across `11` files + `dist/` build).
  - **Research Evaluation Runner**: Run `$env:PYTHONPATH = "backend/src;."; python -m evaluation.runners.run_all`.
- **Interactive Multi-Factory Dashboard Upgrade Verified (Code, HTTP/Postgres Persistence & Vitest/Build):**
  - **Factory Hierarchy & Telemetry History APIs (`migrations/008_factories_and_floor_layout.sql`, `features/assets/`, `features/telemetry/`, `features/twins/`, `app/wiring.py`, `app/api.py`, `run_local_server.py`)**: Added tenant-scoped `Factory`, `FactoryZone`, and `FloorEquipment` persistence (`TestOnlyInMemoryAssetRepository` + `PostgresAssetRepository`) and read-only HTTP routes `GET /v1/factories`, `GET /v1/factories/{id}`, `GET /v1/factories/{id}/floor`, and `GET /v1/machines/{id}/telemetry/history` enforcing caller authorization (`can_inspect_machine`) and masked `404` / `401` `Cache-Control: no-store` responses.
  - **Seeded Demo Plants**:
    - `factory-machining-north` (**North Precision Machining Plant**): `CNC Lathe #1 (Spindle Twin)` (`machine-lathe-01` connected twin preserving `1750 RPM / 65 °C / 2.8 m/s² / 9.4 A` plus stored historical trend points), `Standby Spindle Motor #2` (`machine-new-standby` awaiting telemetry), and illustrative models `Gantry Loading Robot R-1`, `CNC Cell #2 (Floor Layout)`, `Main Pallet Conveyor C-1`.
    - `factory-utilities-west` (**West Utilities & Compression Plant**): `Coolant Pump Drive #1` (`machine-pump-drive-01` connected twin with `rpm/temperature/vibration` + unavailable/unsupported `current` + trend history), `Plant Air Compressor #2` (`machine-compressor-02` connected twin demonstrating genuine `stale` freshness + trend history), and illustrative models `Standby Booster Motor M-01`, `Coolant Return Header Line`.
    - `factory-foreign-press` (**Foreign Press Plant**, `org_foreign_corp`): `Press Motor #2` (`machine-foreign-02`) for cross-tenant factory & asset isolation tests.
  - **Interactive Isometric Floor & Dark Industrial UI (`web/src/features/factory_floor/`, `web/src/features/factory_overview/`, `web/src/app/App.jsx`, `App.css`, `index.html`)**: Lightweight 2:1 isometric SVG floor canvas (`isoGeometry.js`, reusable `CncLatheModel`, `MotorModel`, `RobotCellModel`, `ConveyorModel`, `PumpModel`, `CompressorModel`, zoom/pan/reset, keyboard & touch focus) paired with compact `EquipmentListPanel`, synchronized `EquipmentDetailPanel` (`TwinMonitor` + unsupported signal panel + `TelemetryHistoryChart` SVG trend charts + illustrative-only disclosure), atomic factory switching (immediate detail wipe + `AbortController` / request-generation guard ignoring superseded responses), unified top navigation (`Factory Overview`, `Investigations`, `Knowledge Exchange`), and collapsible `Demo & Session` controls drawer. No new rendering dependencies added (`React 18` + pure interactive SVG/CSS only).
  - **Verification**:
    - `tests/test_factory_and_history_api.py` (4 tests) and `tests/test_postgres_persistence.py` (migration `008` restart retention) + full backend suite: `375` passed (`python -m unittest discover -s tests -p "test_*.py"`).
    - `web/src/features/factory_overview/FactoryOverview.test.jsx` (3 unit tests), `FactoryOverview.integration.test.jsx` (live integration), and updated `web/src/app/App.test.jsx` (2 unit tests) + full Vitest suite (`39/39` passed across `11` files) and `npm run build` (`dist/` clean). Note: `web/vite.config.js` configures sequential single-fork file execution (`fileParallelism: false`, `maxForks: 1`, `testTimeout: 15000`) to prevent laptop worker starvation during integration runs.
    - Live Chrome interactive desktop (`1440x900`) & mobile (`390x844`) browser check via Chrome DevTools MCP (`http://127.0.0.1:5173/` proxying to `:8000`) could not connect because host Chrome remote debugging (`chrome://inspect/#remote-debugging` / `DevToolsActivePort`) was not enabled; desktop/mobile CSS layouts remain verified by responsive media queries and unit/integration suites, while live interactive Chrome clickthrough awaits enabling Chrome remote debugging on the host.

## Demo interface refinement · 14 December 2026

- Reworked the factory overview around a centered isometric cutaway, a left navigation rail, a floating equipment list, and a separate readings panel at desktop widths. Selecting a machine or layout model opens an isolated equipment view with a return action. Reading history and sensor details remain available in that view.
- Added a classroom Simulation view with normal operation and six fault scenarios generated from the project’s existing simulator. Playback, pause, and timeline scrubbing stay in the browser. The view explains the 75 °C example rule, trace provenance, and the distinction between missing measurements and measured zero speed.
- The simulation view links to a saved lathe investigation and sharing workflow, and presents a condensed archived C/D1/D2 comparison with model and pilot limitations. The browser replay neither creates investigation records nor writes to machine twins.
- Verified the updated stage at a 1440×900 viewport, the simulation layout at 390 px, machine-only navigation, the 86.3 °C overheating example, the temperature dropout, the saved finding, and the archived comparison. The Vite production build succeeded.
- Revised investigation and sharing labels for a general audience. Kept the simulated-data labels and linked original findings and evidence.
- Verified the local browser flow from the machining factory to the utilities factory, selected the compressor on the map, opened reading history and an investigation, and visited Shared Cases. The factory overview fit a 390 px viewport without horizontal overflow.

## Pending items

- User/guide sign-off for **Physical Rig Procurement & Lab Safety Approval (`HW-01`, `HW-08`)** (`hardware/motor_gateway/README.md`).
- Enable `chrome://inspect/#remote-debugging` on host Chrome if an interactive live-Chrome browser clickthrough verification of the desktop (`1440x900`) and mobile (`390x844`) multi-factory UI is desired (`DevToolsActivePort` not present on host).
- Optional paid LLM provider evaluation under frozen `evaluation/protocols/pilot_protocol_v1.json` (`CDT-DOC-027`).

## Next task · Stage 06 progression review

Follow [Modular Monolith Build Guide §6](CDT-DOC-032_Modular_Monolith_Build_Guide_v1.0.md), Document 009 §§3–4, 6, and Document 011:

- Await user review of investigation job creation results before connecting background worker execution, language-model reasoning, or document retrieval.

## Decisions still open

Record adopted toolchain versions when the project dependencies are installed. The diagnostic model, hardware parts and physical channel profile, publishing permissions, and final evaluation settings remain open. See the [decision register](CDT-DOC-029_Change_Control_and_Decision_Register_v1.0.md).

### Factory equipment preview

The floor opens centered between the equipment list and readings panel. Selecting equipment on the floor or in the list updates its preview in place. View details opens the selected machine and loads its history. Returning restores the selection. Six focused frontend tests passed, the production build succeeded, and browser checks verified the initial center at widths of 1917, 1440 and 390 pixels.

### College demonstration and local inference

Simulation, Investigations and Shared Cases have dedicated workspaces. Demo guide links four presentation chapters to the corresponding screens. The presenter can show machine selection, readings and history, seven synthetic scenarios, baseline checks, the five diagnostic roles, human review and shared-case handling.

Analyze replay authorizes access to the demo lathe, then analyzes a fresh isolated synthetic run. Monitoring, anomaly detection and retrieval use the project services. Diagnosis and recommendation run separate local Qwen inference calls with evidence-constrained choices. A recommendation receives the preceding diagnosis. Saved investigations and research comparison results retain their original deterministic reasoner attribution. The launcher starts the prepared local services after a restart.

All seven scenarios returned measurements, retrieved passages and two model selections. The browser heating demo showed 96 readings, full temperature coverage, two excerpts, a possible overheating diagnosis and a cooling-record review recommendation. Some other runs returned uncertainty or an overlapping hypothesis. These are demonstration results. The browser checks covered each redesigned workspace at desktop and phone widths. All 41 frontend tests passed and the production build succeeded. Two classroom regressions cover the handoff and model unavailability. Full backend discovery ran 377 tests, with six PostgreSQL-dependent errors while the local database was offline.

### College prototype feature audit · 14 December 2026

Full backend discovery passed all 377 tests on a fresh PostgreSQL 18.6 test database in WSL. All 41 frontend tests and the production build passed. Seven classroom scenarios completed both local model calls. Same-protocol held-out reruns varied on D1, and the classroom analysis still uses a seeded manual library and a temporary result. See [the feature audit](College_Prototype_Feature_Audit.md) for FR-01 through FR-18, browser coverage and remaining integration work.


### End-to-End College Prototype Acceptance Completion · 14 December 2026

All seven missing connections from [College Prototype Feature Audit](College_Prototype_Feature_Audit.md) are implemented, persisted in PostgreSQL, wired into the local Qwen runtime, and verified:

1. **Manuals & SOPs workflow (`migrations/009_manual_applicability.sql`, `features/knowledge/`, `web/src/features/manuals_sops/`)**:
   - Added text-based PDF (`pypdf`) and plain-text section extraction preview (`POST /v1/manuals/extract-preview`), returning explicit HTTP `422` guidance for scanned/image-only PDFs with zero extractable text.
   - Enforced strict factory & machine applicability scopes (`applicable_factory_ids`, `applicable_machine_ids`), draft-first registration, explicit admin/publisher approval (`can_author_knowledge` vs `can_approve_knowledge`, returning HTTP `403` to `viewer-01`), immutable approved revisions requiring `POST /v1/manuals/revisions/{id}/new-revision`, and same-org cross-machine retrieval isolation.
2. **Connected Machine Simulation, 5 Inspectable Roles & Durable Investigations (`features/simulation/`, `classroom_server.py`, `web/src/features/simulation_demo/`)**:
   - Connected simulation directly to selected machine services (`POST /v1/machines/{id}/simulations`, `GET /v1/machines/{id}/scenarios`), updated `classroom_server.py` (`18442`) to bridge directly to `:8000`, isolated synthetic telemetry inside `sim-<run_id>` so `"live"` twins stay untouched, surfaced per-asset unsupported scenarios (`load`/`stall` unavailable on `machine-pump-drive-01` lacking `current`), preserved stable `run_id`/`job_id`, executed two separate non-leaking local Qwen2.5-1.5B calls (`Diagnosis` + `Recommendation`), enabled clickable `/v1/evidence/{id}` citations, exposed honest ambiguous vibration uncertainty & offline-model recovery (`retry_failed`), and wired `"Open this investigation"` directly to the saved `job_id`.
3. **Durable PostgreSQL College Launcher (`Start-CollegeDemo.ps1`, `run_local_server.py`)**:
   - Configures WSL PostgreSQL (`digital_twin_dev`), local `llama-server.exe` (`:18441`), durable `--postgres` backend (`:8000` idempotently applying `001`–`009` while preserving data and refreshing fixed demo session expiry), `:18442` bridge, and Vite (`:5173`). Verified full stop/restart retention across `tests/test_postgres_persistence.py` and live PostgreSQL rehearsal (`rev-doc-55deddcb-1.0-2acd75`, `job-8d26d63f4670`, confirm review, outcome, publication).
4. **D1 Evaluation Reproducibility Fix (`features/knowledge_exchange/service.py`, `evaluation/runners/runner.py`)**:
   - Traced variance across independent processes to non-deterministic `uuid4()` tie ordering on `held_out-ep-015..018` (`FLT-002`, `0.8167` score tie). Preserved original pre-fix archive in `evaluation/results/archive_pilot_v1/`, made hub IDs and tie sorting deterministic, updated `pilotComparison.json`, and re-ran `evaluation.runners.run_all`: `C=0.7833 (47/60)`, `D1=0.7167 (43/60)` (100% deterministic across independent processes and `PYTHONHASHSEED` values, vs `45/60` archived initial run), `D2=0.85 (51/60)`, `NFR-05 p50=4.217ms / p95=31.374ms`.
5. **Verification Summary & Blockers**:
   - **Backend suite**: `386/386` tests passed via `python -m unittest discover -s tests -v`.
   - **Frontend suite & build**: `44/44` Vitest unit & live integration tests passed across 13 files; `npm run build` clean.
   - **Live stack rehearsal & Chrome DevTools note**: Live browser MCP (`chrome://inspect/#remote-debugging` / `DevToolsActivePort`) was unavailable on the host browser; end-to-end live workflows (including Pump PDF SOP, 2-call Qwen on `:18441`, `403`/`404`/`422`, ambiguous vibration, offline Qwen retry, and `.\Start-CollegeDemo.ps1` restart continuity) passed directly against the live stack (`http://127.0.0.1:5173/`). Physical motor rig (`HW-01`, `HW-08`), cloud hosting, and academic committee sign-off remain separate external deliverables.

### Independent full-project retest · 14 December 2026

386 backend tests, 44 frontend tests and the build passed. Browser verification confirmed PDF retrieval, the real model, review and private publication. The restart and offline-model retry preserved the expected IDs. The retest reproduced three gaps in scenario display, sharing target selection and conflicting retries. See the [independent verification report](College_Prototype_Verification_Retest.md).

### Three Retest Defects Fixed & Re-verified · 14 December 2026

All three defects recorded in [College Prototype Verification Retest](College_Prototype_Verification_Retest.md) are fixed with regression coverage before fixes and verified post-fix:

1. **Exact Reviewed Case Handoff to Knowledge Sharing (`InvestigationReview.jsx`, `App.jsx`, `KnowledgeSharing.jsx`, `knowledge_exchange/service.py`)**: Propagates `{ caseId, version }` via `Prepare sharing preview ->`, selects composite `case_id::version`, sends exact `version` to preview creation, validates `status == "validated"` even when `source_case_version` is provided, and alerts cleanly while clearing selection (`""`) if the target case is missing/ineligible.
2. **Simulation Scenario/Machine Clearing & Stale Response Guard (`SimulationDemo.jsx`, `RoleWorkbench.jsx`)**: Render-gates `activeAnalysis` strictly by active `(machineId, scenarioId)`, clears prior run charts, diagnosis, citations, and investigation links immediately on scenario, machine, or session changes, shows `"Run this scenario to see results."` (`workbench-idle-state`), and cancels/ignores delayed responses from superseded requests.
3. **Conflicting Simulation Retry Rejection (`HTTP 409`) & Persistent Request Identity (`investigations/domain.py`, `postgres_repository.py`, `app/wiring.py`, `simulation/role_demo.py`, `simulation/api.py`, `classroom_server.py`)**: Stores canonical `simulation_request` in PostgreSQL (`idempotency_requests_json`), raises `IdempotencyConflictError` (`HTTP 409 Conflict`) on conflicting scenario/machine/parameter retries without mutating stored jobs or telemetry, returns original `run_id`/`job_id`/`scenario` on identical retries (`200`), and preserves `retry_failed` recovery on failed/timed-out jobs across restarts.
4. **Updated Verification Results**:
   - **Backend suite**: `387/387` passed (`python -m unittest discover -s tests -v`).
   - **Frontend suite & build**: `47/47` passed across `13` files (`npx vitest run` against isolated seeded backend on `:18090`); `npm run build` (`dist/`) clean.
   - **Disposable Postgres (`digital_twin_test`) + Live Local Qwen (`qwen-college`) API & Restart Verification**: Verified SOP upload/approval (`doc-5d8c816d v1.0`), live Qwen overheating (`job-bc5630df4c67`) with SOP citation resolution, conflicting simulation retry `409` on `:8000` & `:18442`, dual investigation reviews, private publication of case #2 (`sc-lcase-job-bc5630df4c67 v1.0`, `source_case_id="lcase-job-bc5630df4c67"`, `source_case_version="2.0"`, `private_hold`), and persistence + `409` conflict checks after backend restart while preserving `digital_twin_dev` unchanged (`{'investigation_jobs': 2, 'document_revisions': 1, 'local_cases': 0, 'shared_cases': 0}`).
   - **Browser automation blocker**: Interactive Chrome DevTools clickthrough (`browser` subagent) remained blocked on this host because `C:\Users\Hp\AppData\Local\Google\Chrome\User Data\DevToolsActivePort` was absent (`chrome://inspect/#remote-debugging` disabled).

### Chrome demo verification complete · 14 December 2026

The real-browser retest exposed a stale case version after an outcome. Fixed the investigation explanation to return the currently validated version while preserving the original review. Chrome verified both sharing handoffs, private publication, RAG citation, selection changes, retries and restart persistence. Backend 387/387, frontend 47/47 and production build passed. See the final section of the [verification report](College_Prototype_Verification_Retest.md).

### Full Local Maintenance Decision-Support Upgrade & Empirical Paper Study (Checkpoints U1–U7) · 15 December 2026

Upgraded the repository per the target multi-agent Cognitive Digital Twin architecture (local-only stack; AWS explicitly excluded) and completed empirical evaluation on live `Qwen2.5-1.5B-Instruct`:

1. **Physical Telemetry, ESP32 Firmware & WSL Mosquitto MQTT (U2)**:
   - Added 5-channel `pressure` (`bar`) and non-valid `quality` fault auditing (`migrations/010_telemetry_quality_pressure_and_mqtt.sql`), `MqttTelemetryBridge` (`features/telemetry/mqtt_ingestor.py`), `hardware/mqtt/mosquitto.conf`, and `hardware/mqtt_publisher_fixture.py`.
   - Implemented and compiled PlatformIO ESP32 firmware under `hardware/esp32_firmware/` (`pio run`: RAM 16.0%, Flash 59.7%, `firmware.elf` / `firmware.bin` built). Physical bench sensor wiring remains tracked separately as **`PENDING_HARDWARE_RIG`**.
2. **All Four Knowledge Types, Multi-Agent Coordination, Assistant, Reports & CVFKS Plains (U3–U4)**:
   - Extended Knowledge Library to `manual`, `sop`, `incident_report`, and `maintenance_log` with `retrieval_reason` explanations and historical `v1.0` citation preservation across `v2.0` revisions.
   - Implemented formal 6-role coordinated multi-agent engine (`features/diagnosis/agent_engine.py`, `migrations/011_agent_traces_and_calibration.sql`, bounded `MAX_AGENT_HANDOFFS = 4`, `/v1/agents/contracts`), fixed physical channel symptom triage in `worker.py` across all run scopes, replaced thread-local PG connections with bounded pooling in `app/db.py`, added `POST /v1/assistant/ask`, `GET /v1/investigations/{id}/report` (`json|md|html`), `GET /v1/exchange/examples`, and idempotent partner example seeding on existing DBs (`run_local_server.py`).
3. **Engineer-Centered React UI Redesign (U5)**:
   - Reorganized workspace into left-rail **Factory Overview** -> **Knowledge Library** -> **Fault Simulation** (`What changed vs start` delta strip + `pressure`) -> **Case Files / Investigations** (Observations vs AI vs Engineer labels + `Technical details` toggle) -> **Assistant** -> **Reports** -> **Shared Cases** (`CVFKS` helped vs withheld explainer), applying HRMS / Cafe POS hierarchy & provenance pill patterns.
4. **Live Local `Qwen2.5-1.5B` Benchmark & Paper Evidence (U6)**:
   - Froze `evaluation/protocols/qwen_eval_protocol_v1.json` separately from `evaluation/results/archive_pilot_v1/`.
   - Tuned System B on `dev` (`z >= 4.0`) and evaluated frozen `held_out` (`F1 = 0.974`, `19/20` thermal recall, `0` healthy FP/hr vs fixed `80 °C` System A `F1 = 0.621`).
   - Evaluated paired episodes on live `qwen-college`: `Single_Qwen` **31.7% (19/60)**, `C_Coordinated` **65.0% (39/60)** (`+33.33 pp`, `p = 2e-06`, `1.32` mean calls), `D1_Coordinated` **65.0% (39/60)**, `D2_Coordinated` **68.3% (41/60)** overall and **75.9% (41/54)** resolved (`10.0%` honest abstention; **83.3% vs 66.7%** in `compatible_precedent`), while reporting `FLT-002` overload (`0/10`), `D2` recommendation caution (`40.0%`), and uncalibrated `1.5B` bin collapse (`low=0, moderate=0`) transparently. Generated figures (`fig1..3.png`) and tables (`paper_tables.md/.tex`) via `evaluation.runners.generate_paper_assets`, documented `Paper_Claims_Table.md`, and formalized human usability protocol in `UI_Evaluation_Study_Protocol.md` (**`PENDING_HUMAN_PARTICIPANTS`**).
5. **Final Verification & Local Stack Readiness (U7)**:
   - Added end-to-end Postgres + Mosquitto MQTT + HTTP Qwen stub/outage + restart retention acceptance test (`tests/acceptance/test_full_local_release_acceptance.py`).
   - Updated `Start-CollegeDemo.ps1` to launch WSL Mosquitto `:1883` and pass `--mqtt` alongside `--postgres`, verified live `/v1/agents/contracts` (`ROLES=6`), `/v1/exchange/examples` (`HELPED=1`, `WITHHELD=1`), twin endpoint (`UI=200`), and completed final post-edit checks (counts recorded in final run verification).
   - Host Chrome remote debugging (`C:\Users\Hp\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`) remained disabled on host Chrome, so automated browser screenshots were recorded as blocked rather than bypassed.

### Desktop and mobile demo verification · 15 December 2026

- An isolated Chrome session completed the walkthrough at 1440 × 900 and 390 × 844. The mobile run initially exposed a clipped **Read source** button in the simulation. The simulation layout now fits the viewport and both runs opened a retrieved manual excerpt and downloaded the investigation report. See the [16 screenshots](screenshots/README.md).
- The frontend integration suite now defaults to the documented in-memory fixture on port 18090. An earlier invocation against the persistent demo added synthetic review and outcome records and published version 2.0 of the seeded overheating case. That publication was withdrawn and its audit history retained.
- No serial ports were enumerated on the demo host. Physical trial measurements and participant sessions remain pending. Blank [physical trial](../hardware/motor_gateway/physical_trial_log.csv) and [participant task](templates/ui_task_log.csv) logs are ready for approved sessions.

