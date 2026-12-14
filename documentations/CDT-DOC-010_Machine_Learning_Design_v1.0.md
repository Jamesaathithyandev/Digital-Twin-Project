# Machine Learning Design

**CDT-DOC-010 · Version 1.0 · 24 November 2026**  
**System** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Owner** — Project team  
**Status** — Proposed design for team and guide review

## 1. Design decision

Implement a threshold monitor and a lightweight, healthy-only anomaly detector. Use a robust statistical detector as the initial learned baseline. Compare an Isolation Forest in development if enough independent healthy episodes support a fair comparison. Freeze one detector before the held-out runs. The anomaly output identifies an unusual observation window and the contributing signals where interpretable. The diagnostic workflow uses that evidence to propose a cause for engineer review.

Systems A through D2 share the telemetry and quality assessment path. A uses threshold monitoring. B through D2 add the same learned detector. The charter's diagnostic and retrieval settings determine what happens downstream. Changes to case sharing therefore cannot change the anomaly scores for a paired incident.

## 2. Inputs and episode design

| Input | Required context and behavior |
|---|---|
| Temperature | Named measurement point, unit and valid time range. Derive level and rate of change when coverage supports them. |
| Electrical current | Measurement location and feature definition, such as a mean or RMS value. Compare against compatible sensor and load conditions. |
| Rotational speed | RPM and observation times. A valid zero reading remains distinguishable from a missing channel. |
| Vibration | Feature type, unit, measurement axis where known, and the sensor or processing window. Compare like features. A summary stream cannot produce spectral information absent from its source. |
| Operating context | Machine and profile versions, source, regime and observed or configured load where available. Leave unknown fields explicit. |
| Quality and timing | Valid, late, stale, unavailable or implausible status, observation time, receipt time and replay scope. Keep time basis visible. |

The scenario manifest records the motor profile, configured operating regime, noise, random seed, progression and replay family. Evaluator records add fault onset, end and cause. These labels remain outside the diagnostic path. Healthy episodes include load changes and normal transients. Fault episodes include severity variation and confounders where supported by the simulator.

| Episode | Detection evidence to exercise |
|---|---|
| Healthy | Normal changes under comparable or changing loads. Include transients that resemble fault onset to measure false alerts. |
| FLT-001 Overheating | Temperature level and trend relative to normal operation at comparable load. |
| FLT-002 Mechanical overload | Changes in current and temperature, with possible speed reduction. Include healthy load transitions with overlapping readings. |
| FLT-003 Rotor imbalance | Elevated vibration, with speed and observable features that can help distinguish it from bearing degradation. |
| FLT-004 Bearing degradation | Gradual vibration or thermal changes. Include cases with aggregate vibration only and ones with richer features. |
| FLT-005 Sensor malfunction | Dropout, implausible values or inconsistent sensor reports. Record data-quality alerts separately from machinery anomalies. |
| FLT-006 Motor stall | Simulated speed loss or valid zero RPM with abnormal current. Keep physical trials within the approved rig conditions. |

## 3. Windowing and feature extraction

Use event time to form half-open windows. Capture the observations accepted by the processing cutoff and keep that input set immutable once used for a finding. A late valid measurement remains in history and may enter a separately versioned analysis. Process replays using the effective replay clock and the same windowing rules. Attribute each window to one machine, run scope and compatible source profile.

Proposed simulator pilot settings are 10-second windows, a 2-second stride and a 2-second arrival allowance before initial finalization. Require at least 80% valid expected reporting slots for each channel used to compute a feature. Derive expected slots from the channel profile so duplicate or burst delivery cannot inflate coverage. These settings assume the twin design's one-second simulator summary cadence and require pilot tuning. Measure ingestion-to-display latency separately from anomaly window completion and diagnostic latency.

| Feature group | Pilot extraction |
|---|---|
| Level | Median temperature, current, RPM and compatible vibration summaries. |
| Trend | Temperature change per unit time and speed trend when timestamps span sufficient coverage. |
| Variation | Dispersion or range of observations where suitable for the channel and sensor definition. |
| Context | Operating regime and supported sensor features. Use context to choose a compatible baseline before scoring. |
| Quality | Valid slot count, coverage and missing or stale flags. Pass these to the diagnostic record. Use a separate quality rule for a sensor issue. |

Use available-case summaries only after the coverage requirement passes. For a feature spanning several measurements, require adequate and compatible inputs for each. Skip an unavailable feature and report the reason. If no configured scoring path can evaluate the available subset, return an unscored window with a quality status. Imputation, if later justified, must use a documented method fitted only on permitted training data and must be evaluated separately for its effect on missed faults.

## 4. Detection methods and triggers

### 4.1 Threshold comparator

Use versioned engineering limits and quality rules keyed to the machine, channel and applicable operating profile. Review values using simulator behavior and the approved hardware specification. Evaluate simple threshold alerts for A and retain them alongside ML evidence in B through D2. Record which condition fired, supporting observations, time bounds and rule version. The physical software threshold is an advisory signal. Hardware protection remains independent.

### 4.2 Robust statistical detector

Fit the feature median and median absolute deviation from reviewed healthy training windows in compatible regimes. Express each usable feature's deviation as the absolute difference from its healthy median divided by a robust scale, with a documented positive floor based on feature resolution or healthy variability. The floor limits artificial scores for nearly constant inputs. Use directional deviations only where the development rationale supports them. The pilot aggregate score is the maximum usable feature deviation under a configured coverage rule. Record the contributing features, directions, baseline and window.

Tune the decision threshold on development incidents. Check threshold behavior for each supported sensor profile, since the maximum across more channels has more opportunities to exceed a limit. If a required context or supported feature subset is unavailable, use the rule path and expose the lack of a compatible ML score. If regimes cannot be defined consistently before scoring, evaluate a single documented profile and explicitly report the out-of-regime limitation.

### 4.3 Optional challenger

Evaluate Isolation Forest using a fixed feature schema, a recorded estimator configuration and a fixed seed. Fit preprocessing and the estimator using healthy training episodes. Set its score orientation and threshold during development and record both. The challenger requires a defined supported channel subset and sufficient healthy samples under each evaluated profile. Compare it with the robust detector on equivalent development episodes, using episode F1, false alerts under normal load changes, delay, missing data handling and explanation effort. Select and freeze the simpler detector if the challenger yields weak or inconsistent gains. Evaluate the selected method on held-out episodes after selection.

### 4.4 Incident handling

Use a versioned alert policy to convert irregular window scores into reviewable episodes. Pilot a trigger after two consecutive scored windows exceed the threshold and clear after two consecutive valid windows are below it. Record the candidate onset and confirmation time. Missing or unscored windows cannot supply positive confirmation or healthy recovery evidence. Merge activity belonging to the same active incident and use an idempotency key for its diagnostic job. Record when one incident closes and another starts. Test the effect of persistence on brief severe deviations and measure detection delay. Configured rule alerts can retain their own trigger policy.

## 5. Training data and controlled baselines

Split inputs by episode and replay family before feature fitting, threshold tuning or indexing. Group correlated runs from the same underlying event or replay template where necessary to prevent near-duplicates crossing splits. Use training for healthy reference estimation, development for feature, model and threshold decisions, and held-out episodes for the final comparison. Reserve a distinct machine or operating range if the team intends to measure generalization to that condition. Report when the test design supports only within-profile conclusions.

Keep baseline work under authorized review.

1. Gather healthy candidate windows with traceable source, coverage and operating context. Exclude unsupported sensor profiles and unvalidated anomaly windows.
2. Summarize coverage by independent episode, machine and regime. Establish minimum healthy episodes and valid-window counts with the pilot. Repeated windows from one episode cannot satisfy the independent episode count.
3. Fit and version the transformation, features, reference statistics, thresholds and scope. Run prior representative fault and healthy windows under the candidate and active baselines to identify missed or newly triggered alerts.
4. Review significant updates before activation. Preserve activation history and previous references for historical findings. If the applicable baseline is missing or retired, surface that status and maintain threshold monitoring where supported.
5. Freeze baseline, feature and threshold versions across held-out runs. Keep later reviewed experience or baseline updates outside those runs.

## 6. Output to diagnosis and CVFKS

Each output records the machine, run, evidence window, source, detector and baseline versions, valid and missing features, score when available, decision threshold, alert or quality status and contributing observations. Use qualitative evidence descriptions grounded in measurements. For example, the finding can report that current exceeded its reference under a documented load while speed dropped. It should expose why an unavailable vibration feature leaves multiple causes plausible.

C, D1 and D2 receive the same anomaly evidence and local context for the same incident. The worker may use the feature signature to search for relevant cases. D2's compatibility policy evaluates feature and operating-context comparability outside this detector. Record whether a source feature requires a measurement the receiving twin cannot supply. Applied filters, thresholds and case decisions belong in the Federated Knowledge Sharing Protocol.

## 7. Evaluation

Score the detector on independent labelled episodes with a predefined matching rule. The proposed starting rule matches an alert episode to at most one reference episode on the same machine and run, within the allowed onset tolerance or by a declared overlap rule. One reference episode can receive at most one match. Set the tolerance and how to classify unscorable intervals before formal runs. Count unmatched alert episodes as false positives and unmatched eligible fault episodes as false negatives. Report whether coverage failures were included as misses and show all excluded episodes with reasons.

| Measure | Report |
|---|---|
| Episode precision, recall and F1 | Matched alerts, unmatched alerts and missed reference episodes, with explicit denominators. Charter target of at least 0.90 held-out anomaly F1 remains preliminary. |
| Fault and condition coverage | Episode counts and recall by fault, severity, sensor availability and operating context. Report quality detection separately for FLT-005 and define its treatment in the aggregate before scoring. |
| Healthy false alerts | Alert episodes per monitored hour and healthy incident counts under documented conditions. |
| Detection delay | Distribution of alert confirmation time minus reference onset for matched episodes. Report missed faults separately. |
| Unscored output | Count episodes and windows affected by missing data or unsupported context. Show detector coverage alongside score quality. |
| Downstream diagnosis | Root-cause accuracy, unresolved counts and helpful or harmful paired changes belong to the diagnostic evaluation. Keep the detector frozen for C, D1 and D2. |
| Physical evidence | Record observed channels, approved conditions, data quality and synchronization. Report separately from simulation F1. |

Freeze scenario and split manifests, baseline and preprocessing artifacts, model and threshold versions, code and random seeds, profile versions and detector outputs. Store computation time and output timestamps for diagnosis latency analysis. Report uncertainty at the episode level where the sample supports it. Treat repeated windows as correlated measurements.

## 8. Verification and decisions

| Verification | Acceptance evidence |
|---|---|
| Repeatable extraction | A replay produces the same feature values and window references under the same versions. Late events do not alter a used window. |
| Quality isolation | Valid zero, sensor dropout and out-of-range readings generate distinguishable outputs. Missing data does not become healthy evidence. |
| Regime and profile handling | Incompatible units and unsupported features are skipped or flagged. A changed profile cannot silently reuse an incompatible baseline. |
| Detector reproducibility | Saved artifacts reproduce pilot scores and triggers. Alert retries generate one logical investigation and preserve attempt records. |
| Leakage control | No evaluation episodes or related windows enter fit, tuning or indexed diagnostic evidence. Reference labels remain evaluator controlled. |
| Paired downstream evidence | The same incident yields identical detector inputs and outputs across C, D1 and D2. |
| Live separation | Detector backlog leaves current twin telemetry available. Report model processing time and ingestion-to-display latency independently. |

Confirm physical units, sensor feature availability and reporting cadence in the IoT Hardware Specification. Confirm window settings, coverage, regime rules, baseline sample counts, tuning criteria and trigger behavior after the simulator pilot. Predefine episode matching, exclusions, test volume and uncertainty methods in the Research Evaluation Framework. The proposed detector and numeric settings are starting choices for review.

**Traceability** — CDT-DOC-006 FR-03–07, FR-10, FR-15–16 and NFR-05–07. CDT-DOC-007 worker and storage boundaries. CDT-DOC-008 telemetry, evidence windows and baseline transitions. CDT-DOC-009 diagnosis and candidate orchestration.  
**Revision** — v1.0 · 24 November 2026 · Initial machine learning design.  
**Approval** — Team and guide review pending.
