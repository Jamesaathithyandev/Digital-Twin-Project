import React, { useState } from 'react';

const CHAPTERS = [
  [
    'five_min',
    '5-Minute Script',
    'What to click, say, and verify live in five minutes',
    [
      ['0:00 – 0:50 · Factories', 'Open http://127.0.0.1:5173/ (launched via .\\Start-CollegeDemo.ps1). Stay on Factory: click CNC Lathe #1 on the floor to show the side preview (1750 RPM, 65 °C), then switch to West Utilities Plant and pick Coolant Pump Drive #1. Click View details when needed to show Pump has RPM, Temperature, Vibration — and no Current sensor.'],
      ['0:50 – 1:45 · Manuals & SOPs', 'Open Manuals. Upload a text-based Pump SOP PDF (or paste SOP text with § sections), check Coolant Pump Drive #1 exclusively, click Extract & preview sections, Save as draft (explain drafts stay hidden from retrieval), then click Approve for retrieval. Point out that Lathe cannot retrieve Pump-exclusive manuals, and editing an approved manual creates a new revision (v2.0) instead of rewriting v1.0.'],
      ['1:45 – 2:55 · Simulation & 5 Roles', 'Open Simulation with Coolant Pump Drive #1 selected. Show that Mechanical overload and Motor stall are visibly marked Unavailable because current sensing is absent. Pick Overheating fault and click Run fault scenario. Show the stable Run ID, isolated sim-<run_id> scope (live twin stays at 69.6 °C), and inspect all five tabs: Monitoring, Anomaly detection, Retrieval (shows your newly uploaded Pump SOP), Diagnosis (Qwen Call #1), and Recommendation (Qwen Call #2). Click Read source on a citation.'],
      ['2:55 – 3:55 · Investigation & Review', 'Click Open this investigation (job-...) right inside Simulation. Confirm you landed on the exact job_id created by the run, inspect Reading details showing the document title/revision/locator and model_version, submit Engineer review (Confirmed or Corrected or Unresolved) + Maintenance outcome. Note that switching Demo settings to Observer (Read-only) blocks writes with HTTP 403.'],
      ['3:55 – 5:00 · Shared Cases & Restart', 'Click Prepare sharing preview -> create preview -> approve publication to Shared Cases (then withdraw to demonstrate audience & lifecycle control). Run .\\Start-CollegeDemo.ps1 -Stop and .\\Start-CollegeDemo.ps1 again, reopen that exact job_id in Investigations and Shared Cases, and prove the uploaded manual, revision v1.0 citation, review, and publication survived PostgreSQL restart cleanly.'],
    ],
  ],
  [
    'edge_cases',
    'Edge Cases & Q&A',
    'How the prototype proves safety, honesty, and access boundaries',
    [
      ['Unauthorized account', 'Open Demo settings and switch to Observer MotorCorp (token-viewer-motorcorp) or Foreign Corp (token-admin-foreign). Observer gets 403 Denied when trying to author/approve manuals, run simulations, review investigations, or publish cases; Foreign Corp gets 404 (masked denial) across all Motor Corp assets.'],
      ['Missing manual & scanned PDF', 'Before uploading a Pump SOP, run a fault on Coolant Pump Drive #1 or Air Compressor Motor #2: Retrieval honestly reports Zero matching approved manuals and Diagnosis raises uncertainty instead of fabricating a citation. Uploading a scanned/image-only PDF explains clearly why no extractable text was found.'],
      ['Ambiguous vibration fault', 'Run Rotor imbalance or Bearing degradation (RMS vibration only, no bearing frequency spectrum). Diagnosis states high uncertainty and presents both plausible causes rather than guessing a single certain root cause.'],
      ['Unavailable local model', 'Stop Qwen (:18441) and trigger a simulation run: Monitoring, Anomaly Detection, and Scoped Retrieval still succeed and persist on job_id while Roles 4 & 5 report Qwen offline honestly. Restart Qwen and click Retry local Qwen on the exact same job_id without duplicating telemetry.'],
    ],
  ],
  [
    'research',
    'Evaluation vs Live Demo',
    'Keep the archived substitute research metrics distinct from live Qwen',
    [
      ['Live Qwen demo', 'Uses real local Qwen2.5-1.5B-Instruct (Q4_K_M) via llama-server on loopback port 18441 in two separate constrained calls (Call #1 Diagnosis, Call #2 Recommendation). Scenario answer labels are never sent into model inputs.'],
      ['Archived pilot benchmark', 'Ran offline deterministic substitute models over 60 paired held-out synthetic episodes (no LLM inference costs). Reproducible results: Variant C 47/60 (78.3%), D1 43/60 (71.7%, fixed UUID tie-ordering bug from the initial 45/60 archive kept in archive_pilot_v1/), D2 CVFKS 51/60 (85.0%).'],
      ['Hardware & optional items', 'Physical motor rig trials (HW-01..HW-08), cloud hosting, and academic committee sign-off remain separate deliverables outside this local software prototype.'],
    ],
  ],
];

export function PresenterGuide({ onNavigate }) {
  const [chapterId, setChapterId] = useState(CHAPTERS[0][0]);
  const [, title, summary, rows] = CHAPTERS.find((c) => c[0] === chapterId) || CHAPTERS[0];

  return (
    <section className="presenter-guide" data-testid="presenter-guide">
      <header>
        <h2>Plain-English Demo Guide</h2>
        <p>
          Step-by-step student walkthrough connecting Factory selection, Manuals &amp; SOPs, 5-role Qwen simulation,
          Investigations, Shared Cases, and PostgreSQL restart verification.
        </p>
      </header>
      <div className="guide-layout">
        <nav aria-label="Guide chapters">
          {CHAPTERS.map(([id, label]) => (
            <button
              key={id}
              type="button"
              aria-pressed={chapterId === id}
              onClick={() => setChapterId(id)}
            >
              {label}
            </button>
          ))}
        </nav>
        <article>
          <h3>{title}</h3>
          <p>{summary}</p>
          <dl>
            {rows.map(([term, desc]) => (
              <div key={term}>
                <dt>{term}</dt>
                <dd>{desc}</dd>
              </div>
            ))}
          </dl>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            <button type="button" onClick={() => onNavigate('overview')}>Back to Factory</button>
            <button type="button" onClick={() => onNavigate('manuals')}>Open Manuals &amp; SOPs</button>
            <button type="button" onClick={() => onNavigate('simulation')}>Open Simulation</button>
            <button type="button" onClick={() => onNavigate('investigations')}>Open Investigations</button>
          </div>
        </article>
      </div>
    </section>
  );
}
