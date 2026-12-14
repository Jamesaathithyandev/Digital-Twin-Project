# Problem Statement and Research Gap

**CDT-DOC-002 · Version 1.0 · 24 November 2026**  
**Project** — An Explainable Multi-Agent Cognitive Digital Twin Platform for Intelligent Decision Support  
**Research status** — CVFKS approved as the primary research direction. Its effectiveness remains an open empirical question.

## 1. Problem statement

A maintenance engineer investigating elevated motor vibration may retrieve a case from another plant where a bearing replacement resolved the fault. The source engineer can verify that outcome. Whether it helps diagnose the receiving motor depends on what was measured, at what speed and load, and whether competing explanations such as rotor imbalance fit the local evidence. A confident recommendation based on the wrong precedent can turn a correct local diagnosis into an incorrect one. Discarding all external experience also has a cost, particularly for a newly commissioned twin with little local history.

**Research problem.** Given the receiving motor’s observations, its local maintenance history and a set of authorized external cases, how should a cognitive digital twin decide which cases can support the engineer’s diagnosis, explain that decision and fall back to local evidence when applicability is uncertain? Under what operating conditions does that policy improve root-cause identification, and how often does it make a previously correct diagnosis worse?

The original 0th Review introduces cloud sharing of validated experience on slides 2 and 10. Slide 4 describes a general absence of collaboration between twins. Published work on shared twins and maintenance knowledge exchange requires a narrower premise. The practical uncertainty concerns the effect of admitting a particular case into a particular diagnosis. The Project Charter v1.0, §§10–11, supplies the motor scenarios, tenant boundaries and local-only comparator for investigating that question.

## 2. What the literature already establishes

The targeted investigation used the approved method name and functional search terms covering industrial maintenance case reuse, adaptation-guided retrieval, cross-organization maintenance knowledge sharing, collaborative condition monitoring and negative transfer in population-based health monitoring. Studies were selected for overlap with a specific project decision. The comparisons below use original papers, publisher records and author manuscripts. Where only a publisher abstract or overview was available, the inference is limited to what it describes. This is a targeted investigation, with no systematic coverage or priority claim.

| Prior work and evidence | Consequence for CVFKS |
|---|---|
| Aamodt and Plaza describe retrieving, reusing, revising and retaining cases. Reuse includes judging which parts of a solution carry over. [Foundational CBR paper](https://doi.org/10.3233/AIC-1994-7104) | A validated case lifecycle and adaptation of prior experience have established precedents. |
| Rasovska, Chebel-Morello and Zerhouni explicitly consider similarity **and adaptability** when representing industrial diagnosis and repair cases. [FLAIRS paper](https://cdn.aaai.org/FLAIRS/2007/FLAIRS07-081.pdf) | An applicability score alone would be a weak novelty claim. The project must show what recipient-side checks change on held-out incidents. |
| Boral, Chaturvedi and Naikan use gearbox fault histories and health indicators to isolate faults and suggest maintenance tasks. [Gearbox case study](https://doi.org/10.1108/JQME-05-2018-0039) | Industrial fault diagnosis from historical cases is an appropriate baseline. The project varies access to cases beyond the receiving organization. |
| A machine-tool maintenance planning study uses adaptation-guided retrieval incorporating concept relevance and similarity. A separate industrial maintenance study combines similar past cases and multiple experts’ beliefs. [Machine-tool planning study](https://www.sciencedirect.com/science/article/pii/S0736584518301418) · [Collaborative expert reuse study](https://www.sciencedirect.com/science/article/abs/pii/S0950705113001810) | Both contextual selection and expert input have direct maintenance precedents. Source approval and recipient applicability therefore need separate definitions and observations. |
| MKShareNet demonstrates cross-organization maintenance knowledge exchange among stakeholders for maintenance planning. Haße et al. derive shared-twin design principles using collaborative condition monitoring. [MKShareNet](https://doi.org/10.1016/j.jclepro.2020.124541) · [Shared digital twins](https://doi.org/10.1007/s12599-022-00751-1) | Controlled exchange and cross-company twins are established. Successful delivery of an authorized record demonstrates access, while diagnostic utility requires an outcome comparison. |
| Research on population-based structural health monitoring selects transfer strategies by expected value and examines how dissimilar structures can yield worse target classification. [Decision framework](https://arxiv.org/abs/2307.06978) · [Quantifying transfer value](https://arxiv.org/abs/2311.03083) | The decision to withhold transfer already has a principled precedent. These studies address transfer learning across structures. Here the transferred unit is a citable maintenance episode, and harm is measured against the same twin’s local diagnosis. |

### Closest competing explanations of the contribution

**Collaborative maintenance already combines stakeholders and reuse.** Wan and colleagues developed a collaborative maintenance planning prototype for high-value machine tools and evaluated it with a machine-tool example. Read alongside adaptation-guided machine-tool CBR, this is a stronger challenge to the project’s originality than either literature stream considered alone. A demonstration in which one twin finds another organization’s useful case would largely reproduce an established capability. The evidential advance sought here is a record of *all* receiving incidents, including cases retrieved successfully that subsequently misled the diagnosis. [Wan et al., 2016, University of Greenwich research repository](https://gala.gre.ac.uk/id/eprint/16632/) · [Adaptation-guided maintenance planning study](https://www.sciencedirect.com/science/article/abs/pii/S0736584518301418)

**The local cognitive twin is a substantive baseline.** Zappa, Franciosi, Polenghi and Voisin describe a cognitive twin for maintenance fault detection and diagnosis. Lin and colleagues’ MAKG framework brings specialized agents, graph knowledge and retrieval-augmented generation to industrial maintenance. These approaches give a local system credible diagnostic capabilities before federation is introduced. A comparison of a threshold alarm with a full federated assistant would combine too many changes to attribute the difference to sharing. System C therefore retains the local reasoning, retrieval and explanation available to System D. Published performance figures from other tasks cannot serve as scores for C. [Zappa et al., institutional research record](https://re.public.polimi.it/handle/11311/1309121) · [Lin et al., Journal of Manufacturing Systems](https://www.sciencedirect.com/science/article/abs/pii/S0278612526000452)

**Transfer risk needs a receiving-side reference.** Wang and colleagues formalize negative transfer in terms of target performance when a learning procedure can use source data. Population-based structural health monitoring brings this question closer to maintenance by considering whether information from another structure is worth using. CVFKS adapts the comparison to a different unit of transfer. A retrieved case can be incompatible yet ignored by the diagnostic agent. Conversely, an apparently plausible case can move the agent away from a correct answer. Applicability labels measure selection quality. Paired C/D diagnostic outcomes measure observed harm. Neither measure can substitute for the other. [Wang et al., CVPR 2019](https://openaccess.thecvf.com/content_CVPR_2019/html/Wang_Characterizing_and_Avoiding_Negative_Transfer_CVPR_2019_paper.html) · [Decision framework for population-based SHM](https://arxiv.org/abs/2307.06978)

## 3. Defensible contribution

The reviewed evidence establishes the individual ideas of sharing, context-sensitive reuse, expert review and selective transfer. It leaves a specific empirical question unresolved for the charter’s motor testbed: **how much does explicit recipient-side applicability assessment change diagnostic gains and losses when both variants can retrieve the same engineer-approved external cases?** The proposed contribution is a reproducible decision policy and a paired experiment that exposes those gains and losses, including cases where withholding evidence costs a correct diagnosis. The name *Context-Aware Validated Federated Knowledge Sharing* (CVFKS) designates the project method. The literature comparison supports investigating this question and does not establish worldwide uniqueness.

### Proposed case decision

1. **Validate at the source.** An engineer records machine and sensor characteristics, operating envelope, fault signature, confirmed cause, intervention, observed outcome, evidence references and applicability limits. Assign a version, provenance and approval status. A suspected diagnosis alone cannot become a confirmed shared case.
2. **Authorize publication and retrieval.** Each organization retains its private store. A centralized exchange exposes an approved, minimized case to authorized recipients. Keep private documents and unrestricted raw telemetry local. Check authorization and current version at retrieval so a withdrawn case cannot enter a new diagnosis. Federation here exchanges experiences without training a joint model.
3. **Assess at the recipient.** Check mandatory compatibility conditions such as component presence and interpretable sensor units. Missing critical metadata triggers abstention from that case. For eligible cases, a candidate score combines normalized machine compatibility, fault-signature similarity, operating-condition overlap and evidence quality. Select nonnegative weights summing to one and a threshold on development incidents. Freeze both before testing.
4. **Explain and retain the decision.** Record the case version, matching or conflicting observations, missing fields and reason for acceptance or rejection. A local diagnosis can proceed without an external case. The receiving engineer reviews the recommendation and records the eventual outcome separately from the source case.

For example, if the source decision depended on a bearing-specific vibration feature that the recipient’s sensor cannot resolve, similar overall vibration levels cannot establish that match. The twin should preserve rotor imbalance as a candidate and tell the engineer which observation is missing. The example specifies expected behavior for a test, not an observed result.

### From research gaps to observable evidence

| Research gap in this setting | Evidence the project must produce | Finding that would weaken the proposed claim |
|---|---|---|
| GAP-001 · Recipient applicability | Independent judgements for compatible cases and misleading near-matches, with the machine, sensor or operating condition behind each judgement. | Ordinary D1 retrieval identifies applicable cases as reliably as D2 at comparable coverage. |
| GAP-002 · Reliability of validated experience | For each published case, distinguish the observation, engineer-confirmed cause, action taken and outcome observed. Mark uncertainty about why the action worked. | Reviewers repeatedly disagree about the diagnostic inference even with complete source records. |
| GAP-003 · Harmful transfer | Pair each D1 and D2 output with C on the same incident. Inspect losses as well as gains. | D2 reduces harmful reversals only by withholding nearly every external case, including useful ones. |
| GAP-004 · Traceable explanations | Follow a generated claim back through case version, supporting observation and recipient compatibility decision. | Citations resolve correctly but support only a shared symptom, while the explanation claims a confirmed local cause. |
| GAP-005 · Attribution to CVFKS | Compare D1 and D2 with a common exchange snapshot and report differences by mismatch type and local-history availability. | The apparent improvement disappears when repeat windows from the same fault episode are grouped. |

### What the applicability score means

For a source case that passes the mandatory checks, the proposed ranking rule is **S = wₘM + w_fF + wₒO + wₑE**, with each component scaled to [0, 1] and nonnegative weights summing to one. M describes machine and component compatibility. F describes agreement between observable fault features. O describes overlap of operating conditions such as load and rotational speed. E describes how well the source evidence supports its diagnosis. S ranks evidence for review. Interpreting S as a probability that the recipient has the same fault would require a separate calibration study.

| Input | Evidence available before the recipient’s diagnosis | Decision implication |
|---|---|---|
| Machine and component | Motor family, component type and sensor location | A physically absent component excludes a case that attributes a fault to it. Differences within a supported family may reduce its rank. |
| Fault signature | Comparable vibration, current, temperature and speed measurements, with units and measurement windows | A missing critical feature makes its agreement unknown. A different unit can be converted only if the measurement quantity and conversion are known. |
| Operating conditions | Speed range, load regime, start-up or steady operation | A current rise during start-up and a sustained rise at steady load need different interpretations even when their peak values match. |
| Evidence and limits | Inspection or test supporting the source diagnosis, intervention outcome, known confounders and case version | Improvement after multiple simultaneous repairs provides weak support for assigning the improvement to any single repair. |

Fit weights and threshold on development incidents, recording an equal-weight reference and the reason for any adjustment. Keep authorization, withdrawal and critical incompatibilities outside the weighted sum. Document the handling of optional missing fields in advance. Otherwise a case with sparse metadata could acquire a high score simply because all of its difficult comparisons were omitted.

### Worked decision across three twins

Twin A publishes an approved bearing-degradation episode. Its engineer documented the vibration feature, operating speed, inspection finding and subsequent intervention. Twin B has a comparable motor with a sensor capable of resolving that feature. Twin C reports elevated overall vibration from a sensor that supplies only an aggregate reading.

| Decision point | Twin B | Twin C |
|---|---|---|
| Basic retrieval, D1 | The authorized bearing case enters the evidence set through its vibration match. | The same case can enter through the same symptom. |
| Recipient assessment, D2 | If the observed feature, operating range and component agree, admit the case as supporting evidence. | If feature-level agreement is essential to this precedent, withhold it and record which measurement is missing. |
| Engineer-facing explanation | Identify the matched observations and what local inspection would still need to confirm. | Explain why the source case could not distinguish bearing degradation from rotor imbalance here. Continue local reasoning. |
| Evaluation | If C already diagnosed Twin B correctly, a relevant citation raises coverage but yields zero diagnostic gain on that incident. | If local reasoning was correct, D1 became wrong and D2 stayed correct, record a harmful D1 reversal and a loss avoided by D2. |

The converse is equally informative. If Twin C truly has the same fault and D1 corrects a local error while D2 withholds the useful case, record the lost opportunity. These hypothetical paths specify how to interpret observed results. The experiment has yet to establish their frequency.

## 4. Comparative evaluation

Retain the charter’s four systems. D1 and D2 are experimental settings of System D.

| System | Evidence and reasoning available | Comparison supported |
|---|---|---|
| A | Threshold monitoring | Monitoring baseline. Score alert detection where A produces alerts. |
| B | A plus ML anomaly detection and local retrieval-augmented generation | Local AI baseline. |
| C | B plus multi-agent reasoning and explainable diagnosis, local evidence only | Paired reference for measuring help or harm from external cases. |
| D1 | C plus authorized, source-validated external cases retrieved by ordinary symptom relevance | C–D1 estimates the effect of making shared cases available under basic retrieval. |
| D2 | D1 plus recipient compatibility checks, applicability ranking and abstention | C–D2 tests the charter’s federation hypothesis. D1–D2 isolates the incremental effect of the proposed selection policy as a whole. |

Run C, D1 and D2 on identical incidents with the same local history, diagnostic model, prompts, evidence budget and generation settings. D1 and D2 receive the same eligible exchange snapshot and initial candidate pool. Both enforce validation, authorization and withdrawal. Only D2 applies recipient-side selection. D2 may return fewer cases. Log those counts to detect gains produced by simply declining almost every transfer.

**Test cases.** Use the charter’s three organizations and three twins. Simulate overheating, mechanical overload, rotor imbalance, bearing degradation, sensor malfunction and motor stall, alongside healthy operation. Pair compatible examples with misleading near-matches, including similar vibration at different speeds, and include missing metadata and a cold-start recipient. Split by incident and replay family before indexing or tuning. Exclude injected labels, test answers and alternate windows of the same episode from retrieval. A reviewer should label source–target applicability from evidence and predefined criteria before seeing the variant decisions.

| Question | Outcome and denominator |
|---|---|
| Does sharing improve diagnosis? | Top-ranked root-cause accuracy on the same labelled fault incidents for C, D1 and D2. Count diagnostic abstentions as unresolved and report them separately. Report per-fault counts and paired accuracy differences. |
| Does D2 reduce negative transfer? | For each D variant, count incidents correct under C and wrong or unresolved under D, divided by all paired fault incidents. Also report the reverse transitions. Net accuracy gain equals gains minus losses divided by paired incidents. |
| Does selection recognize incompatibility? | Applicable accepted cases / all accepted cases, and incompatible rejected cases / all labelled incompatible candidates. Report candidate counts and the fraction of incidents receiving external evidence. Mark an empty denominator undefined. |
| When is sharing useful? | Repeat paired gains, losses and coverage by cold-start status, context match and fault category. Report incident-level uncertainty where sample size permits. |
| Can the engineer inspect the reasoning? | Audit whether case IDs resolve to approved versions and whether each cited record actually supports the stated diagnostic inference. Report citation coverage separately from reviewer-assessed support. |

Keep the charter’s anomaly F1, diagnosis time, recommendation correctness and tenant-isolation checks as supporting measures. Targets such as 80% root-cause accuracy are planning benchmarks. Lower harm with near-zero coverage, or higher mean accuracy accompanied by frequent harmful reversals, warrants reporting both outcomes. An inconclusive D1–D2 difference leaves the incremental value of recipient-side assessment unresolved.

### Interpreting the paired experiment

The charter’s primary hypothesis concerns the value of federation relative to local reasoning. Preselect root-cause accuracy on held-out fault incidents for C versus D2 as its primary outcome. The method-specific hypothesis concerns *selection*: D2 will produce fewer harmful reversals than D1 on misleading near-matches while preserving useful transfer on compatible incidents. These hypotheses can yield different answers. C–D2 can favor federation even when ordinary D1 retrieval performs equally well. D1–D2 can favor context checks even when neither federated variant improves on C overall.

| Outcome for a single incident | Interpretation |
|---|---|
| C wrong, D1 correct, D2 correct | External evidence helped under both policies. This outcome supports sharing but provides no incremental diagnostic gain for D2. |
| C correct, D1 wrong, D2 correct | D2 avoided a loss observed under D1. Check the logs to establish whether rejection, reranking or an unrelated reasoning change explains the result. |
| C wrong, D1 correct, D2 wrong | D2 lost a useful transfer. Inspect the threshold, missing metadata and source-case rank. |
| C correct, D1 correct, D2 wrong | D2 introduced harm. Investigate whether reranking promoted a misleading case or excluded a helpful competing explanation. |
| All three wrong | Selection alone may be insufficient. Examine local observability, diagnostic reasoning and correctness of the reference label. |

Define cold start by the amount of local case history made available *before* the evaluation incident. Use the same local-history condition for all three variants. Evaluate a condition with no usable external cases as a check on local fallback. Preserve a separate healthy-operation set for false alarms so a no-fault conclusion has an unambiguous reference. For stochastic diagnostic models, use matched runs and report variability. Multiple outputs from one fault episode remain one clustered incident for uncertainty estimates.

Lock the applicability rubric and, where feasible, have two reviewers judge candidate cases without seeing the system decision or generated diagnosis. Allow an *insufficient evidence* label alongside applicable and incompatible. Report how those cases were handled, the raw disagreement count and the final adjudication. A reviewer may agree that a bearing case warrants inspection without agreeing that it establishes a confirmed bearing fault. Assess explanation support at that level of specificity.

### Boundaries of inference

A clear D2 advantage would support the combined policy on the tested distribution. It would leave open which scoring component caused the gain. If enough distinct episodes are available, compare mandatory checks alone with checks plus ranking on the same candidate pool. This secondary comparison can tell the team whether a simpler policy accounts for most of the improvement. If there are too few incidents for that comparison, report counts and examples and reserve component-level claims.

Treat privacy and diagnostic utility as separate outcomes. Test whether another tenant can retrieve an unapproved, unauthorized or withdrawn record. Then test whether an approved summary retains enough information to support a diagnostic inference. Passing the first check says little about the second. Preserving both outcomes in the report makes the cost of withholding sensitive fields visible.

## 5. Scope and limitations

The 12-week, ₹5,000–₹10,000 proof of concept starts in simulation. The final demonstration combines one physical motor with two simulated machines. Report physical observations separately and restrict hardware trials to safe, reproducible conditions. A single motor cannot establish performance across real fleets or independent companies. Simulator assumptions, duplicated fault signatures and artificially clean operating metadata can all favor the proposed checks.

Source validation can preserve a mistaken diagnosis. Applicability labels may vary between engineers, and removing confidential details may remove evidence needed to assess a match. Record disagreements and insufficient-evidence cases. Logical isolation and access tests establish behavior for the tested configuration only. The experiment measures diagnostic outcomes and traceability. Claims about downtime, industrial reliability, financial savings or deployment-scale confidentiality would require separate field evidence.

**Basis for review.** The original 0th Review, slides 2, 4–5 and 9–10, supplies the motivation and proposed platform. Project Charter v1.0, §§10–11 and its evaluation targets, governs the scenarios, federation model and comparator systems. CVFKS refines the receiving twin’s use of external evidence. The contribution can be defended through the published policy, held-out comparisons and documented failure cases even if the experiment finds no improvement.

