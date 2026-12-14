import React, { useEffect, useState } from 'react';
import './ReportsPage.css';

export function ReportsPage({
  apiBaseUrl = '',
  sessionToken = '',
  selectedMachineId = '',
  selectedJobId = null,
  machines = [],
  onSelectMachine,
}) {
  const [jobs, setJobs] = useState([]);
  const [activeJobId, setActiveJobId] = useState(selectedJobId || '');
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const activeMachineId = selectedMachineId || machines[0]?.machine_id || '';

  useEffect(() => {
    setJobs([]);
    setReport(null);
    setError(null);
    if (!activeMachineId || !sessionToken) return;
    let active = true;
    fetch(`${apiBaseUrl}/v1/machines/${encodeURIComponent(activeMachineId)}/investigations`, {
      headers: { Authorization: `Bearer ${sessionToken}` },
    })
      .then((r) => r.json().then((d) => ({ ok: r.ok, d })))
      .then(({ ok, d }) => {
        if (!active) return;
        const list = ok && Array.isArray(d.investigations) ? d.investigations : [];
        setJobs(list);
        if (selectedJobId && list.some((j) => j.job_id === selectedJobId)) {
          setActiveJobId(selectedJobId);
        } else if (list.length > 0) {
          setActiveJobId(list[0].job_id);
        } else {
          setActiveJobId('');
        }
      })
      .catch(() => {
        if (active) setError('Unable to load investigations for report.');
      });
    return () => {
      active = false;
    };
  }, [apiBaseUrl, sessionToken, activeMachineId, selectedJobId]);

  useEffect(() => {
    setReport(null);
    setError(null);
    if (!activeJobId || !sessionToken) return;
    let active = true;
    setLoading(true);
    fetch(`${apiBaseUrl}/v1/investigations/${encodeURIComponent(activeJobId)}/report?format=json`, {
      headers: { Authorization: `Bearer ${sessionToken}` },
    })
      .then((r) => r.json().then((d) => ({ ok: r.ok, d })))
      .then(({ ok, d }) => {
        if (!active) return;
        if (!ok) {
          setError(d.error || 'Could not generate report.');
        } else {
          setReport(d);
        }
      })
      .catch(() => {
        if (active) setError('Network error loading maintenance report.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [apiBaseUrl, sessionToken, activeJobId]);

  const downloadFormat = async (fmt) => {
    if (!activeJobId) return;
    const resp = await fetch(
      `${apiBaseUrl}/v1/investigations/${encodeURIComponent(activeJobId)}/report?format=${fmt}`,
      { headers: { Authorization: `Bearer ${sessionToken}` } }
    );
    if (!resp.ok) return;
    const blobText = await resp.text();
    const mime = fmt === 'html' ? 'text/html' : fmt === 'md' ? 'text/markdown' : 'application/json';
    const blob = new Blob([blobText], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `maintenance-report-${activeJobId}.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="reports-page" data-testid="reports-page" aria-label="Maintenance Reports">
      <header className="reports-header no-print">
        <div>
          <h2>Maintenance Reports</h2>
          <p>
            Verified, restart-durable maintenance report assembled from stored telemetry, AI hypotheses, citations,
            engineer sign-off, and observed interventions.
          </p>
        </div>
        <div className="reports-controls">
          {machines.length > 0 && (
            <select
              value={activeMachineId}
              aria-label="Report machine"
              onChange={(e) => onSelectMachine && onSelectMachine(e.target.value)}
            >
              {machines.map((m) => (
                <option key={m.machine_id} value={m.machine_id}>
                  {m.display_name}
                </option>
              ))}
            </select>
          )}
          {jobs.length > 0 && (
            <select
              value={activeJobId}
              aria-label="Report investigation"
              data-testid="report-job-select"
              onChange={(e) => setActiveJobId(e.target.value)}
            >
              {jobs.map((j) => (
                <option key={j.job_id} value={j.job_id}>
                  {(j.original_finding?.leading_cause || 'Investigation').replaceAll('_', ' ')} ({j.status})
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            className="reports-btn-primary"
            disabled={!report}
            data-testid="btn-print-report"
            onClick={() => window.print && window.print()}
          >
            Print / Save PDF
          </button>
          <button
            type="button"
            className="reports-btn-secondary"
            disabled={!report}
            data-testid="btn-download-md"
            onClick={() => downloadFormat('md')}
          >
            Download Markdown
          </button>
        </div>
      </header>

      {error && (
        <div className="reports-error" role="alert">
          {error}
        </div>
      )}

      {loading && <div className="reports-card">Generating verified report…</div>}

      {!loading && !activeJobId && !error && (
        <div className="reports-card" data-testid="reports-empty">
          No investigations recorded yet for this machine. Run a fault simulation or open an investigation first.
        </div>
      )}

      {report && (
        <article className="reports-sheet" data-testid="maintenance-report-sheet">
          <div className="reports-sheet-top">
            <div>
              <h3>{report.machine.display_name}</h3>
              <p className="reports-sub">
                Sites: {report.machine.factory_names?.join(', ') || 'Unassigned'} · Telemetry provenance:{' '}
                <strong>{report.report_metadata.source_provenance || 'unknown'}</strong>
              </p>
            </div>
            <span className="reports-decision-pill" data-testid="report-decision-badge">
              Engineer decision: {report.engineer_decision.current_decision}
              {report.engineer_decision.final_cause ? ` (${report.engineer_decision.final_cause})` : ''}
            </span>
          </div>

          <section className="reports-section">
            <h4>What happened &amp; Diagnostic finding</h4>
            <p>
              <strong>AI Leading Cause:</strong>{' '}
              {(report.finding.leading_cause || 'unresolved').replaceAll('_', ' ')} ·{' '}
              <strong>Uncertainty:</strong> {report.finding.uncertainty} — {report.finding.uncertainty_reason}
            </p>
            {report.finding.recommendations?.length > 0 && (
              <ul>
                {report.finding.recommendations.map((rec) => (
                  <li key={rec.recommendation_id}>
                    <strong>[{rec.priority}]</strong> {rec.action} — <em>{rec.purpose}</em>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="reports-section">
            <h4>Pinned telemetry readings ({report.readings.length})</h4>
            <ul className="reports-compact-list">
              {report.readings.slice(0, 8).map((r) => (
                <li key={r.evidence_id}>
                  <code>{r.observed_at}</code> · {r.summary} ({r.provenance})
                </li>
              ))}
            </ul>
          </section>

          <section className="reports-section">
            <h4>Verified citations ({report.citations.filter((c) => c.source_type !== 'observation').length})</h4>
            <ul className="reports-compact-list">
              {report.citations
                .filter((c) => c.source_type !== 'observation')
                .map((c) => (
                  <li key={c.evidence_id}>
                    <strong>{c.title}</strong> {c.version ? `(v${c.version})` : ''} [{c.locator}] — {c.excerpt}
                  </li>
                ))}
            </ul>
          </section>

          <section className="reports-section">
            <h4>Timeline</h4>
            <ul className="reports-compact-list">
              {report.timeline.map((t, idx) => (
                <li key={idx}>
                  <code>{t.timestamp}</code> · <strong>{t.label}</strong>: {t.detail}
                </li>
              ))}
            </ul>
          </section>

          <section className="reports-section">
            <h4>Engineer review &amp; Maintenance intervention outcome</h4>
            {report.engineer_decision.reviews.length === 0 ? (
              <p>Pending engineer review sign-off.</p>
            ) : (
              <ul>
                {report.engineer_decision.reviews.map((rv) => (
                  <li key={rv.review_id}>
                    <strong>{rv.decision.toUpperCase()}</strong> ({rv.reviewed_at}, {rv.reviewer_user_id}):{' '}
                    {rv.rationale}
                  </li>
                ))}
              </ul>
            )}
            {report.intervention_and_outcome.outcomes.length === 0 ? (
              <p>No physical intervention or observed outcome recorded yet.</p>
            ) : (
              <ul>
                {report.intervention_and_outcome.outcomes.map((out) => (
                  <li key={out.outcome_id} data-testid="report-outcome-entry">
                    <strong>{out.intervention_taken}</strong> → {out.observed_result} (Fault resolved:{' '}
                    {String(out.resolved_fault)}, {out.recorded_at})
                  </li>
                ))}
              </ul>
            )}
          </section>

          <details className="reports-tech-details">
            <summary>Technical details</summary>
            <p>
              Job ID: <code>{report.report_metadata.job_id}</code> · Model: <code>{report.finding.model_version}</code>{' '}
              · Stop reason: <code>{report.finding.stop_reason || 'standard'}</code>
            </p>
          </details>
        </article>
      )}
    </section>
  );
}
export default ReportsPage;
