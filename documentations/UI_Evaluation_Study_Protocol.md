# UI Usability & Decision-Support Evaluation Protocol

**Status:** **PENDING — Human participant trials and institutional review sign-off have not been executed yet.**  
No synthetic participant counts, timings, error rates, or satisfaction scores are reported in this repository.

---

## 1. Research Question & Scope Separation

- **Human Decision-Support Study Question:** *Does presenting an engineer with machine-scoped evidence (readings, anomaly scores, approved SOP locators) alongside compatibility-checked external precedents improve maintenance decision accuracy, citation verification correctness, or task completion speed compared with unvetted or fragmented views?*
- **Strict Separation of Claims:** Automated model accuracy (`Single_Qwen` vs `C_Coordinated` vs `D1_Coordinated` vs `D2_Coordinated`) and human UI task usefulness are measured as distinct claims. Automated backend metrics cannot stand in for participant trials.

---

## 2. Study Conditions & Crossover Design (Planned)

- **Design:** Within-subject or counterbalanced two-condition crossover (n = 12–16 engineering students / maintenance trainees, subject to departmental review):
  - **Condition A (Baseline Unscoped / D1-like View):** Floor dashboard + investigation findings without compatibility withholding explanations or machine-scoped citation drawers.
  - **Condition B (CDT Decision-Support UI — C/D2 Integrated):** Redesigned workspace with Factory switcher -> Machine history (`TwinMonitor`) -> Investigation (`Case files`) -> Citation drawer -> Knowledge Library -> Assistant & Maintenance Report export + plain-language CVFKS withholding notices.
- **Scenario Counterbalancing:** Fault episodes paired across non-overlapping machines (`CNC Lathe #1` thermal overheating vs `Coolant Pump Drive #1` bearing degradation vs missing-sensor `Compressor #2` / spectral ambiguity) to minimize learning carry-over.

---

## 3. Standardized Engineering Tasks

Each participant completes four timed benchmark tasks sequentially on a standardized seeded instance (`http://127.0.0.1:5173`):

| Task ID | Objective | Expected Primary Path | Completion Criterion |
| :--- | :--- | :--- | :--- |
| **T1 — Locate Failing Equipment** | Identify which machine across North Machining & West Utilities requires urgent attention. | **Factory Overview** floor node + **Equipment list** -> `View Machine history`. | Participant selects the faulted asset (`> 78 °C` or `> 4.5 m/s²` alert state) without misselecting illustrative equipment. |
| **T2 — Inspect Alert Evidence** | Separate live/simulated readings from AI interpretation and cite the supporting signal. | **Machine history** -> open active finding in **Investigations** -> read evidence cards & Technical details trace. | Correctly names primary anomaly channel, timestamp window, and provenance (`simulated` / `physical`). |
| **T3 — Open Governing SOP Passage** | Verify the maintenance rule supporting the proposed cause and confirm applicability. | Click SOP citation link in Investigation -> verify document title, revision, section (`§`), and machine applicability in **Knowledge Library** (or Q&A verification in **Assistant**). | Correctly identifies the applicable approved manual revision and excludes unapproved or foreign-machine drafts. |
| **T4 — Produce Reviewed Maintenance Report** | Record an engineer confirmation/correction & intervention outcome, then generate a printable report. | Submit **Engineer review decision** (`confirmed` / `corrected` / `unresolved`) -> record outcome -> click **Print / Export Maintenance Report** -> download Markdown or HTML. | Exported report matches saved database record (`job_id`, `cause`, `citations`, engineer decision, outcome). |

---

## 4. Planned Quantitative & Qualitative Metrics

For each task (`T1`–`T4`), trained proctors record using a structured log sheet (and optional screen capture under consent):
1. **Task Completion (`0` / `1`):** Unassisted completion within a 180-second ceiling per task.
2. **Time-on-Task (`seconds`):** Elapsed wall-clock time from prompt handoff to completed milestone.
3. **Interaction Errors (`count`):** Wrong workspace clicks, misread provenance (e.g., mistaking simulated run for live sensor), wrong manual selected, or submitting without opening a citation.
4. **Hesitation Points (`qualitative log`):** UI labels, affordances, or handoff transitions where the participant pauses >= 8 seconds or asks for clarification.
5. **Post-Task Trust & Comprehension Probe (5-point Likert, unvalidated descriptive):** Clarity of Observation vs AI vs Engineer labels, usefulness of plain-language CVFKS withholding explanation, and willingness to approve shared case publication.

---

## 5. Current Evidence Status

Use the [blank task log](templates/ui_task_log.csv) to record one row per participant, condition and task after departmental approval and consent. Record participant codes only. Keep completed logs in private study storage.

- **Protocol Document:** Ready (`UI_Evaluation_Study_Protocol.md`).
- **Software Readiness:** All target screens (`Factory`, `Simulation`, `Investigations`, `Knowledge Library`, `Assistant`, `Reports`, `Shared Cases`) implemented and automated Vitest + browser workflow tests verified.
- **Participant Execution Status:** **`PENDING_HUMAN_UI_TRIALS`** — Pending participant scheduling and institutional/departmental approval. Results table will be populated solely from logged participant sessions once conducted.
