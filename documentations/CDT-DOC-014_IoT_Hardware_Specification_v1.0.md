# IoT Hardware Specification

**CDT-DOC-014 · Version 1.0 · 24 November 2026**  
**System** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Functional hardware baseline proposed for team and guide review. Component selection and purchase approval are pending.

## 1. Purpose and physical test boundary

Build one instrumented low-voltage motor rig that can send identifiable measurements into its digital twin through the common ingestion path. The rig demonstrates sensor acquisition, timestamping, data quality, source provenance and twin synchronization. The other two demonstration twins use simulated sources. Simulate all six charter faults, including stall, overload and bearing degradation. Physical trials are limited to approved normal operating conditions and safe variations within the accepted rig envelope.

This specification defines the required functions, component selection checks and integration evidence. The team will confirm component ratings, exact wiring, sampling configuration and safe operating limits from the selected parts and available lab equipment before assembly.

## 2. System configuration

~~~mermaid
flowchart LR
    Power[Approved low-voltage supply and protection] --> Motor[Mounted and guarded motor]
    Motor --> Sensors[Temperature vibration current and speed measurements]
    Sensors --> Controller[Acquisition controller]
    Controller --> Ingest[Authenticated telemetry API]
    Ingest --> Twin[Physical motor twin]
~~~

Use one registered physical source for the rig. The acquisition controller reads or receives the selected sensor measurements and packages summaries for the gateway or API. Motor power and local stop authority remain physically independent of the twin. A hardware or network problem may interrupt telemetry without preventing the operator from stopping the rig. The application exposes readings, quality and maintenance advice.

| Assembly | Functional specification | Selection evidence |
|---|---|---|
| Motor and mount | One low-voltage motor with documented operating ratings and a rigid fixture. Rotating parts and any speed target are secured and guarded for the approved tests. | Motor and mount specification, mechanical fit and available guarded working area. |
| Supply and driver | Supply, driver and protection stay within the approved motor and electrical ratings. Provide a local stop or isolation method. | Review continuous and startup demand, supply and driver capacity, protection, wiring and connector ratings together. |
| Acquisition controller | Sufficient interfaces and timing capability for the four channels, an event identity scheme and access to the gateway or network. | Check voltage compatibility, supported interfaces, timing resolution, buffering capacity and firmware support for each sensor. |
| Sensors and fixtures | Temperature, vibration, current and rotational speed measurements are identifiable at documented points on the rig. | Check range, resolution, mounting, measurement semantics and ability to validate output against a reference. |
| Gateway and network | Send authenticated summaries to the project's telemetry interface. Report disconnects and operate within a bounded local buffer. | Test credentials, replay and reconnect, timestamp handling and local network access. |
| Protection and consumables | Enclosure or guarding, secured wiring, mounting hardware and strain relief appropriate to the selected parts. | Record an inspection before energizing. Include these items in the procurement estimate. |

## 3. Measurement channels

| Channel | Required physical meaning | Acquisition and verification |
|---|---|---|
| Temperature | Degrees Celsius at a named motor surface location, with ambient temperature recorded separately if measured. | Document attachment method and expected thermal response. Compare with an available reference instrument under stable, approved conditions and record the residual difference. |
| Vibration | Acceleration summary along a documented mounting axis, preferably RMS in m/s² where supported by the selected sensor and method. | Record mounting point and orientation, raw sampling rate, summary window and treatment of gravity or offsets. Compare repeatability between stationary observations and normal running observations. Identify the limits of any relative check when a calibrated reference is unavailable. |
| Electrical current | Amperes at a documented point, such as motor supply current. Specify whether the summary is instantaneous, mean or RMS. | Verify zero or offset with the motor inactive as appropriate. Compare readings against a suitable reference across approved operating points. Check the measurement path against expected current and permitted startup demand. |
| Rotational speed | Revolutions per minute estimated from a documented measurement method and secured target if used. | Record pulses per revolution, timing method and observation interval. Compare with an independent reference where available. A confirmed stationary reading and an unavailable speed channel are distinct. |

Vibration feature capability matters to CVFKS. A sensor that reports an aggregate acceleration summary supports aggregate comparison only. Expose spectral or order features only when the acquisition bandwidth, sensor mounting and processing have been verified. Record unavailable features in the physical twin's profile. A source case that relies on one of those features may be withheld by D2.

### 3.1 Sampling and timestamp profile

The pilot may start with approximately one telemetry summary per second where the channel supports it. This aligns with the simulator's initial reporting cadence. Actual raw acquisition rates depend on the sensor and the feature. For example, vibration RMS requires multiple raw samples within its documented window. The reporting interval, aggregation span and raw sampling rate are separate configuration values.

Capture each observation time or aggregation interval with its clock basis. Prefer verified source time for aligned measurements. If reliable source time is unavailable, use a documented gateway time basis and record the limitation. Maintain a separate API receipt timestamp. Choose and record per-channel freshness limits after measuring normal cadence and jitter. The simulator's proposed three-interval stale rule provides a starting reference for the pilot. Delay or dropout tests should verify the physical profile independently.

## 4. Firmware and telemetry contract

| Field or behavior | Requirement |
|---|---|
| Source registration | Bind the device identity to one authorized physical machine and its channel profile. Keep credentials in provisioned configuration outside the project repository and demonstration logs. |
| Observation identity | Assign an event identifier unique within the registered source and live scope, including across restart. Send the same identifier for a retry of the same reading. |
| Measurement payload | Include source and event identifiers, matching registered machine, channel key, value and unit, observation time or window, and available quality indicators. Identify physical provenance through the registered binding. |
| Quality and completeness | Flag missing, clipped, implausible or otherwise invalid observations as applicable to the sensor. Represent a missing reading explicitly. Preserve documented valid zero readings. |
| Buffering and reconnect | Buffer a bounded volume of readings with original timestamps and IDs. On reconnect, retry according to the configured policy. Record dropped readings and allow the service to deduplicate retried events. |
| Twin synchronization | Keep the latest valid observation per channel and expose timing, provenance and freshness. Late deliveries enter history without replacing a newer observation. |
| Firmware configuration | Version the channel profile, units, sensor metadata, reporting cadence and calibration record. Record the firmware build or revision used in each trial. |

The hardware gateway uses POST /v1/telemetry from CDT-DOC-007. The gateway or sensor adapter can translate device-specific formats into the common contract. Verify that a source credential cannot write to the wrong machine or another tenant. A network interruption should leave the twin's last valid observation visible with its timestamp and stale status.

## 5. Calibration and readiness

1. **Inspect the rig with power isolated.** Review part ratings, mounting, guards, secure connections, the stop method and the approved operating envelope. Resolve issues before energizing.
2. **Check sensors at rest.** Record temperature, vibration, current and speed at known or documented resting conditions. Verify how the firmware represents unavailable signals. Keep raw readings or reference notes used for calibration.
3. **Verify under approved normal operation.** Compare observable channels to suitable reference readings where available, and record sampling settings, locations, environmental context and measurement differences. Set acceptance tolerances for the selected instruments before trial sign-off.
4. **Check repeated measurements.** Repeat comparable normal runs. Document drift, unstable mounting, clipping or unexplained differences. If a reference is unavailable, record repeatability and the limitation on absolute accuracy.
5. **Verify twin and stop behavior.** Confirm machine and channel identity, timestamps and valid values in the twin. Verify the independent local stop method under the agreed lab procedure. Exercise telemetry disconnect and reconnect in controlled conditions.
6. **Record capability and approval.** Attach the channel and calibration records to the versioned device profile. List observable and unavailable features and identify who approved the rig for the planned trials.

The lab or project supervisor should review applicable physical operating conditions before hardware tests. Stop the trial if guarding or mounting shifts, the rig exceeds its approved limits, a required protection fails, or the operator observes unexpected heating, smell, sound or vibration. Record the event and resume only after inspection and approval. The demonstration does not require deliberate physical fault injection.

## 6. Procurement and budget

Hardware purchasing follows the charter gate. Show simulated transmission, ingestion, storage, twin synchronization and basic anomaly detection. Then review actual sensor requirements, availability, expenditure and the complete rig before ordering.

| Budget scenario | Charter hardware allocation |
|---|---:|
| ₹5,000 total | ₹2,250 |
| ₹7,500 working plan | ₹3,375 |
| ₹10,000 total | ₹4,500 |

Prepare a bill of materials with each motor, driver, power source, controller, sensor, fixture and protective component. For each line record quantity, exact part or available lab asset, compatibility evidence, item and delivery cost, lead time and ownership. Distinguish borrowed equipment from purchases. Confirm the combined cost and any reallocation under the charter's review process. These amounts are project allocations. The final list requires current supplier information and confirmation of lab assets.

Procurement review should resolve four questions. Can the available motor and fixtures support a guarded demonstration? Can the controller measure the required channels with acceptable timing and interface compatibility? Can the team verify the measurements with the reference equipment available? Does the complete rig, including protection and shipping, fit the approved amount and Week 10 integration milestone?

## 7. Physical trials and acceptance evidence

| ID | Trial | Acceptance evidence |
|---|---|---|
| HW-01 | Assembly inspection | Record ratings, physical protections, approved conditions, independent stop check and reviewer sign-off before the demonstration. |
| HW-02 | Channel verification | Temperature, vibration, current and speed traces retain units, timestamp basis and measurement definition. Document reference checks, residual differences and unavailable features. |
| HW-03 | Normal operation to twin | Record a repeatable approved sequence, such as steady running and a normal stop. Show correct machine and physical source identity with synchronized readings and quality status. |
| HW-04 | Connectivity interruption | Stop telemetry in a controlled test. The twin marks stale data and retains prior observations. On reconnect it accepts new readings and deduplicates retries. |
| HW-05 | Source isolation | A physical source cannot update an unrelated asset. Replay updates only its own scope, and simulated history remains distinguishable from hardware history. |
| HW-06 | Display timing | Record receipt-to-display latency under the selected physical reporting and UI refresh settings. Report the distribution and share within the charter's 3-second target. Measure observation-to-display only where clock quality supports it. |
| HW-07 | Capability handoff | The physical profile names readable channels and feature limits. A D2 check can identify when evidence required by a shared case is unavailable. |
| HW-08 | Final evidence package | Save profile and firmware revisions, wiring or setup record for selected parts, calibration observations, approved conditions, measurements, trial outcomes and limitations. |

Report physical telemetry and twin integration separately from simulated fault detection and CVFKS accuracy. If a planned channel or trial is unavailable, document the effect on hardware acceptance and any approved scope change. Keep simulation and replay available during hardware recovery.

## 8. Open decisions and document control

Confirm the physical motor, supply, driver, controller, sensors, mounting and reference instruments after availability and budget review. Set part-specific ratings, measurement points, raw acquisition rates and acceptance tolerances before assembly or formal trials. The summary cadence and calibration approach are proposed starting points. The Engineering and Evaluation documents should capture any measured timing or feature limits that constrain anomaly detection or transfer.

**Traceability** — Project Charter §§7.2, 10 and 16–18. CDT-DOC-003 SCP-02, SCP-03 and SCP-07. CDT-DOC-004 physical and procurement gates. CDT-DOC-006 FR-02–05, FR-16 and NFR-05. CDT-DOC-007 ingestion, CDT-DOC-008 twin profiles, CDT-DOC-010 feature compatibility and CDT-DOC-013 recipient context.  
**Revision** — v1.0 · 24 November 2026 · Initial IoT hardware specification.  
**Approval** — Team and guide review pending.
