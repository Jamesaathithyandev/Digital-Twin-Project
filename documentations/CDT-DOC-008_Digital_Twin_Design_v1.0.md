# Digital Twin Design

**CDT-DOC-008 · Version 1.0 · 24 November 2026**  
**System** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Proposed design for team and guide review

## 1. Purpose and design boundary

A twin is the tenant-scoped digital representation of a registered motor. It tracks the current measurement state, preserves historical observations, associates anomalies with evidence windows and exposes diagnostic findings and engineer review. It supplies the receiving-machine context for CVFKS. The application API owns synchronization and read access. The background worker evaluates anomalies and diagnoses. This preserves live monitoring when inference is slow or unavailable.

Support three organizations and three twins. Start with simulated sources and show one physical motor and two simulated machines in the final demonstration. Replay uses the common telemetry contract and a separate run scope. The simulator produces reproducible telemetry. The twin represents the observed machine state and supports advisory decisions. Physical operation remains under human control.

## 2. Twin records and ownership

| Record | Key fields and relationships |
|---|---|
| Asset and twin | Tenant ID, stable machine ID, display name, machine category, component inventory, active source binding and profile revision. Each registered machine has one live twin. |
| Channel profile | Channel key, measurement quantity, canonical unit, accepted input units, expected reporting interval, freshness limit, validation bounds and sensor capability. Profiles are versioned. |
| Source binding | Registered source ID, machine ID, source type, permitted channels and active binding revision. Credentials authorize the source identity and registered assets. |
| Observation | Source and event ID, machine, run scope, channel, value and unit, observation time, receipt time, quality, profile version and original provenance. |
| Channel snapshot | Pointer to latest valid observation, most recent quality issue where applicable, freshness, and revision. Maintain one snapshot per channel and active source in the corresponding run scope. |
| Evidence window | Machine and run scope, inclusive start and exclusive end time, selected observation identifiers, profile versions, cutoff and completeness information. |
| Anomaly and investigation | Evidence window, baseline version, configuration, detected symptoms, AI hypotheses, citations and engineer review history. |
| Reviewed baseline | Machine, channel and operating regime, healthy evidence references, derived statistics or model reference, review decision and activation history. |

Private records remain tenant-scoped. The source binding prevents an incoming asset identifier from selecting another tenant. Experiment sessions add their own run scope even when replaying observations associated with an existing machine. Live and experimental snapshots, anomalies and investigations remain independently addressable.

## 3. Telemetry semantics

| Initial channel | Proposed canonical representation | Context needed to interpret it |
|---|---|---|
| Temperature | Degrees Celsius for a named measurement point | Measurement location, sensor range and whether the signal is surface, ambient or another defined quantity. |
| Vibration | Named feature with an explicit unit and time window, such as acceleration RMS in m/s² | Feature definition, axis or sensor orientation, sampling capability and window. Separate aggregate values from frequency or order features. |
| Electrical current | Amperes for a named measurement channel | Measurement point and whether the reading is instantaneous, averaged or RMS. |
| Rotational speed | Revolutions per minute | Sensor capability, direction if measured and method used to derive the rate. |

Register separate channel keys for distinct quantities or features even where their units match. Convert only when the quantities are compatible and a known conversion exists. Preserve original units and reported quality for traceability. Numeric plausibility bounds come from the active simulation or hardware profile. A legitimate fault value can be outside a healthy operating range while remaining a valid measurement. Keep sensor plausibility checks separate from anomaly thresholds.

Use observation time to order measurements and receipt time to measure software latency and record availability. A replay payload retains original provenance and identifies its replay session and effective timeline. For historical or replay analysis, evaluate freshness against the selected time on that timeline. Where physical observation time cannot be verified, record its time basis and distinguish receipt-to-display latency from sensor-to-display latency.

### 3.1 Ingestion and projection

1. Authenticate the source and resolve its machine, tenant, allowed channels and run scope from registered bindings. Reject mismatches and inactive bindings.
2. Validate event identity, timestamps, channel, unit and value or explicit missing state. Persist valid readings and record quality events for rejected values, with reasons where authorized.
3. Use the registered source, run scope and event ID as the deduplication key. An identical retry returns the original disposition. A conflicting payload using the same identifier is recorded as a conflict and leaves the original observation intact.
4. For valid observations, update the channel snapshot atomically with observation persistence or through a recoverable, idempotent projection. Choose the greater observation time. For equal observation times within the same source, prefer the earlier persisted receipt and use event ID as a stable final tie-breaker. Keep the other valid reading in history.
5. Use the current source binding when presenting live state. When switching from simulation to hardware, record a new binding revision and show the physical channels as awaiting readings until data arrives. Preserve the simulated history under its own provenance.
6. Supply accepted observations to the anomaly pipeline. Keep the API path responsive while asynchronous jobs prepare diagnoses.

Keep a record of the profile and source revision applied to an observation so reprocessing can reproduce validation. Evidence already attached to an investigation remains stable when a late reading arrives. A new analysis can include that reading and creates a distinct evidence window or revision.

## 4. Channel state and machine presentation

Show freshness, channel quality, and diagnostic status independently. A motor can have an open investigation while communication is healthy. A missing current value cannot indicate normal current.

| Condition | Twin behavior |
|---|---|
| Registered channel has received no valid readings | Show awaiting data or unavailable with source and channel name. |
| Latest valid reading is within the freshness limit | Show its value, timestamp and source. Surface subsequent invalid or missing reports as a separate quality issue. |
| Latest valid reading is older than the freshness limit | Mark it stale, retain the last observed value and show its time. Expose the channel as stale to diagnostics. |
| Latest valid reading is zero | Display the value as observed. Use channel quality and context to distinguish a valid stationary motor reading from missing or faulty data. |
| Source is switched or revoked | Stop accepting updates from the former binding and show the state for the active source. Authorized users can inspect the former history. |
| Investigation exists | Display observed anomaly and current review state. Use separate labels for suspected cause and engineer-confirmed outcome. |

For the initial simulator pilot, use a one-second reporting interval for summary channels and mark a channel stale after three expected intervals. These are proposed starting values. Tune each channel against expected reporting cadence, tolerated jitter and the software latency target. The vibration summary update cadence does not establish the raw sensor sampling rate. Set hardware values with the IoT specification. Determine freshness at read time or through a periodic state update so a stopped stream becomes stale without waiting for its next packet.

The minimum twin view shows asset and tenant, source, channel values and timestamps, freshness, anomaly indicators and links to authorized investigations. The charter's optional 3D view reads the same state. Show a component highlight as suspected when it comes from AI inference, and provide the underlying status as text.

## 5. Evidence windows, anomaly and diagnosis

The anomaly processor groups observations into versioned windows. Each window records expected and observed channels, missing or stale measurements, source provenance, time bounds and the observation identifiers available by its processing cutoff. Use a documented event-time policy for late arrivals. Keep the window length, stride and minimum coverage in ML Design. The evaluator records those settings and keeps all windows from one episode in the same split.

The diagnostic worker receives an immutable evidence package with the machine profile, active baseline reference, observation window, anomaly evidence, known operating context and any missing critical measurements. Evidence references point to original observation IDs or documented aggregates. A model can suggest a root cause or inspection. An engineer records confirmations, corrections and outcomes in a separate review history. The twin preserves both records.

| Condition | Handoff behavior |
|---|---|
| Window includes adequate evidence | Emit measured features and anomaly results with source and baseline references. |
| Required channels are missing or stale | Provide available observations with quality flags. Mark the unsupported feature unavailable. Allow an unresolved diagnosis. |
| Replay is active | Send the run scope and effective time in the evidence package. Keep evaluator reference labels outside this interface. |
| Worker fails or exchange is unavailable | Retain live state and evidence. Mark the diagnostic attempt failed or local-only as applicable, with the reason. |

## 6. Controlled healthy baselines

Maintain a stable baseline for the configured machine and operating regime. Build an initial candidate from explicitly reviewed healthy windows with compatible sensor definitions and adequate coverage. Preserve input references, feature and profile versions, operating bounds and approval. The ML Design defines feature extraction, fit method, minimum evidence and significance criteria.

| State | Conditions and effect |
|---|---|
| Candidate | Proposed from traceable healthy evidence. Keep out unvalidated anomalies and any observation with inadequate quality. |
| Under review | Compare the candidate with the active reference and document why a normal operating change warrants an update. |
| Active | Authorized activation affects subsequent inference for that machine and regime. Keep earlier versions available for authorized historical review. |
| Rejected or retired | Retain rationale and identity. A retirement or rollback changes the active reference through a recorded transition. |

Evaluation runs pin the same baseline for C, D1 and D2. Live learning or a later engineer decision shall not alter a frozen evaluation snapshot. If the load regime or sensor profile changes and there is no applicable baseline, expose that uncertainty to anomaly detection and diagnosis.

## 7. CVFKS recipient context

The twin sends a versioned recipient context before the diagnostic outcome is known. Provide generalized equipment and component attributes, available sensor quantities and features, operating conditions, observed fault signature, provenance and quality flags. Distinguish observed values from profile limits and unknown values. A component omitted from inventory is unknown unless the profile confirms absence.

Both D1 and D2 use the same authorized pool in paired comparisons. D2 checks that the recipient can observe the evidence a source case relies on. A motor with aggregate vibration can share a symptom with a published bearing case while lacking the measurement needed to compare its bearing-specific feature. The context therefore records that capability as unavailable. D2 may withhold the case and continue with local evidence. Save the policy version, case version and reason with the investigation. Only the approved case summary enters the exchange.

## 8. Simulation and physical handover

| Scenario | Signal behavior for repeatable simulation |
|---|---|
| Healthy | Representative steady and changing loads, sensor noise and normal transitions. |
| FLT-001 Overheating | Temperature trajectory that can be compared against healthy conditions at comparable load. |
| FLT-002 Mechanical overload | Current and temperature changes with possible speed reduction. Include healthy load transitions for comparison. |
| FLT-003 Rotor imbalance | Elevated vibration with features available only where the simulated sensor profile supports them. |
| FLT-004 Bearing degradation | Progressive vibration or thermal changes with a misleading near-match to rotor imbalance. |
| FLT-005 Sensor malfunction | Dropout, inconsistent values or implausible readings on a named channel. |
| FLT-006 Motor stall | Simulated speed drop or zero speed with abnormal current. |

Store scenario version, seed, start state, source profile and replay settings. Keep injected event labels under evaluator control. During the procurement gate, show simulated transmission, ingestion, storage, twin synchronization and basic anomaly detection and review sensor requirements and budget. Later, pair the low-voltage rig with its own profile and run only approved physical conditions. Confirm which channels are actually observable and preserve evidence of clock handling and calibration. Physical trial reports distinguish telemetry integration from fault-diagnosis results on simulated episodes.

## 9. Verification and open decisions

| Verification | Expected evidence |
|---|---|
| Ownership and source binding | A registered stream updates only its assigned twin. Unauthorized asset reads and source mismatches are denied. |
| Retries and ordering | Identical retries have one effect. A conflicting duplicate leaves the original intact. Late and equal-time observations produce deterministic current state and retained history. |
| Quality and freshness | Stopped streams become stale without a new sample. Missing, invalid and valid zero readings are distinguishable. |
| Source switching and replay | A new binding begins with its own readings. Replay never overwrites live state. Repeating a seed and run configuration reproduces the intended timeline. |
| Evidence integrity | Existing window references stay stable after late data. Test labels are absent from diagnostic inputs, prompts and retrieval. |
| Baseline review | An unvalidated anomaly fails admission. An authorized update affects subsequent inference and keeps prior references resolvable. |
| CVFKS context | The same approved case reaches D1 and D2. Missing critical recipient capability yields a withholding reason in D2. |
| Display performance | Measure ingestion receipt to display under stated collection and refresh settings. Report distribution and share within the charter's 3-second target. |
| Physical integration | Approved trials update the physical twin through the shared contract and retain distinct source provenance. |

Confirm hardware ranges, reporting cadence, clock source and permitted trials in the IoT Hardware Specification. Confirm windowing, baseline criteria and model inputs in ML Design. Finalize compatibility fields and transfer thresholds in the Federated Knowledge Sharing Protocol. Freeze run settings and the latency acceptance statistic in the Research Evaluation Framework. The simulator freshness values and equal-time tie-breaker are proposed defaults for implementation review.

**Traceability** — CDT-DOC-006 FR-02–06, FR-08–10, FR-13–16 and NFR-05. CDT-DOC-007 telemetry, twin state, diagnosis, storage and replay contracts.  
**Revision** — v1.0 · 24 November 2026 · Initial digital twin design.  
**Approval** — Team and guide review pending.
