import React, { useEffect, useState } from 'react';
import pilotComparison from './pilotComparison.json';

function formatCitationTag(cit) {
  if (!cit) return null;
  if (typeof cit === 'string') return cit;
  return cit.evidence_id || cit.key || null;
}

const ROLE_TABS = [
  ['monitoring', '1. Monitoring'],
  ['anomaly_detection', '2. Anomaly detection'],
  ['retrieval', '3. Retrieval'],
  ['diagnosis', '4. Diagnosis'],
  ['recommendation', '5. Recommendation'],
  ['agent_trace', '6. Workflow trace'],
];

export function RoleWorkbench({
  analysis,
  running,
  machine,
  scenarioLabel,
  apiBaseUrl = '',
  sessionToken = '',
  onRun,
  onRetryOfflineModel,
  onOpenInvestigations,
  onOpenManuals,
  onOpenSharing,
}) {
  const [activeRole, setActiveRole] = useState('monitoring');
  const [citationDetail, setCitationDetail] = useState({
    loading: false,
    evidenceId: null,
    data: null,
    error: null,
  });

  useEffect(() => {
    setCitationDetail({ loading: false, evidenceId: null, data: null, error: null });
  }, [analysis?.run_id, analysis]);

  const roles = analysis?.roles || {};

  const openCitation = async (evidenceId, fallbackInfo = null) => {
    if (!evidenceId) return;
    if (!(sessionToken || '').trim()) {
      if (fallbackInfo) {
        setCitationDetail({
          loading: false,
          evidenceId,
          data: {
            evidence_id: evidenceId,
            status: 'accessible',
            title: fallbackInfo.document_title || fallbackInfo.heading || evidenceId,
            version: fallbackInfo.document_revision || '1.0',
            locator: fallbackInfo.section_locator || '',
            content: fallbackInfo.text || '',
          },
          error: null,
        });
      }
      return;
    }

    setCitationDetail({ loading: true, evidenceId, data: null, error: null });
    try {
      const resp = await fetch(`${apiBaseUrl}/v1/evidence/${encodeURIComponent(evidenceId)}`, {
        headers: {
          Accept: 'application/json',
          Authorization: sessionToken.toLowerCase().startsWith('bearer ')
            ? sessionToken
            : `Bearer ${sessionToken}`,
        },
      });
      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setCitationDetail({
          loading: false,
          evidenceId,
          data: fallbackInfo
            ? {
                evidence_id: evidenceId,
                status: 'preview',
                title: fallbackInfo.document_title || evidenceId,
                version: fallbackInfo.document_revision || '',
                locator: fallbackInfo.section_locator || '',
                content: fallbackInfo.text || '',
              }
            : null,
          error: payload.error || 'Could not resolve citation from evidence endpoint',
        });
        return;
      }
      setCitationDetail({ loading: false, evidenceId, data: payload, error: null });
    } catch {
      setCitationDetail({
        loading: false,
        evidenceId,
        data: null,
        error: 'Network error fetching evidence source.',
      });
    }
  };

  const statusBadge = (status) => {
    if (!status) return 'Pending';
    if (status === 'completed') return 'Completed';
    if (status === 'empty') return 'None matched';
    if (status === 'unavailable') return 'Offline / paused';
    return status;
  };

  return (
    <section className="role-workbench" data-testid="role-workbench">
      <header>
        <div>
          <h3>Five-role local analysis</h3>
          <p>
            Two separate local <strong>Qwen2.5-1.5B-Instruct · Q4_K_M</strong> calls inspect telemetry, anomaly
            checks, and machine-scoped approved SOPs without seeing the scenario answer.
          </p>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          <button
            type="button"
            className="workbench-run"
            onClick={onRun}
            disabled={running}
            data-testid="btn-run-analysis"
          >
            {running ? 'Running simulation & Qwen…' : `Run ${scenarioLabel || 'scenario'}`}
          </button>
          {analysis?.job_id && onOpenInvestigations && (
            <button
              type="button"
              onClick={() => onOpenInvestigations(analysis.job_id, analysis.machine?.machine_id || machine?.machine_id)}
              data-testid="btn-open-this-investigation"
            >
              Open this investigation ({analysis.job_id})
            </button>
          )}
        </div>
      </header>

      <div className="bench-note-strip" style={{ marginTop: 10, fontSize: 12.5, color: 'var(--quiet)' }}>
        <span>
          <strong>Live Qwen demo</strong> vs archived synthetic benchmark (model substitute): Variant C{' '}
          {pilotComparison.variants.C.correct}/{pilotComparison.variants.C.episodes}, D1{' '}
          {pilotComparison.variants.D1.correct}/{pilotComparison.variants.D1.episodes} (reproducible; initial archive was{' '}
          {pilotComparison.variants.D1.archivedInitialCorrect}/{pilotComparison.variants.D1.episodes}), D2{' '}
          {pilotComparison.variants.D2.correct}/{pilotComparison.variants.D2.episodes}.
        </span>
      </div>

      {!analysis && (
        <div className="role-result" style={{ marginTop: 12 }} data-testid="workbench-idle-state">
          <p>
            <strong>Run this scenario to see results.</strong> Select a scenario above and start a run to view live
            monitoring, anomaly checks, SOP citations, and diagnosis for{' '}
            <strong>{scenarioLabel || 'the selected scenario'}</strong>.
          </p>
        </div>
      )}

      {analysis && (
        <div
          style={{
            marginTop: 12,
            padding: '8px 12px',
            borderRadius: 9,
            background: '#252630',
            border: '1px solid #ffffff16',
            display: 'flex',
            flexWrap: 'wrap',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '8px 16px',
            fontSize: 13,
          }}
          data-testid="run-metadata-bar"
        >
          <span>
            <strong>{analysis.machine?.display_name}</strong> · Isolated run ({analysis.job_status})
          </span>
          <details>
            <summary style={{ cursor: 'pointer', color: 'var(--accent)' }}>Technical details</summary>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px 14px', marginTop: 6, fontSize: 12 }}>
              <span>Run ID: <code data-testid="sim-run-id">{analysis.run_id}</code></span>
              <span>Scope: <code>{analysis.run_scope}</code></span>
              <span>Investigation: <code data-testid="sim-job-id">{analysis.job_id}</code></span>
              {analysis.stop_reason && <span>Stop reason: <code>{analysis.stop_reason}</code></span>}
            </div>
          </details>
        </div>
      )}

      {analysis?.error && (
        <div className="workbench-error" role="alert" style={{ marginTop: 10 }} data-testid="workbench-error">
          <p>{analysis.error}</p>
          {!analysis.model_available && onRetryOfflineModel && (
            <button type="button" onClick={onRetryOfflineModel} data-testid="btn-retry-offline-model">
              Retry local Qwen on investigation {analysis.job_id}
            </button>
          )}
        </div>
      )}

      {analysis && (
        <>
          <div className="role-pages" role="tablist" aria-label="Five diagnostic pipeline roles">
            {ROLE_TABS.map(([id, label]) => {
              const st = roles[id]?.status;
              return (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={activeRole === id}
                  aria-pressed={activeRole === id}
                  data-testid={`role-tab-${id}`}
                  onClick={() => setActiveRole(id)}
                >
                  {label} {st ? `(${statusBadge(st)})` : ''}
                </button>
              );
            })}
          </div>

          {/* 1. Monitoring */}
          {activeRole === 'monitoring' && (
            <div className="role-output" data-testid="role-panel-monitoring">
              <div className="role-result">
                <h4>Monitoring readings</h4>
                <p>
                  Collected <strong>{roles.monitoring?.total_samples}</strong> isolated readings across{' '}
                  <code>{analysis.run_scope}</code>. Final window coverage:{' '}
                  <strong>{Math.round((roles.monitoring?.window_coverage ?? 0) * 100)}%</strong>.
                </p>
                {roles.monitoring?.unavailable_channels?.length > 0 && (
                  <p style={{ color: '#fcd34d' }}>
                    Unconnected on this machine: {roles.monitoring.unavailable_channels.join(', ')}.
                  </p>
                )}
                {roles.monitoring?.sample_evidence_ids?.length > 0 && (
                  <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {roles.monitoring.sample_evidence_ids.slice(0, 4).map((ev) => (
                      <button key={ev} type="button" onClick={() => openCitation(ev)}>
                        Inspect {ev}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <div className="role-result">
                <h4>Channel window vs start-of-run reference</h4>
                <dl>
                  {Object.entries(roles.monitoring?.channels || {}).map(([ch, m]) => (
                    <div key={ch}>
                      <dt>{ch}</dt>
                      <dd>
                        {m.sample_count}/{m.expected_samples} samples · init{' '}
                        {m.initial_median ?? '—'} → window median <strong>{m.window_median ?? '—'}</strong> {m.unit}
                      </dd>
                    </div>
                  ))}
                </dl>
              </div>
            </div>
          )}

          {/* 2. Anomaly Detection */}
          {activeRole === 'anomaly_detection' && (
            <div className="role-output" data-testid="role-panel-anomaly_detection">
              <div className="role-result">
                <h4>Rule &amp; baseline assessment</h4>
                <dl>
                  <div>
                    <dt>75 °C rule</dt>
                    <dd>{roles.anomaly_detection?.threshold_status || 'not applicable'}</dd>
                  </div>
                  <div>
                    <dt>Baseline</dt>
                    <dd>
                      {roles.anomaly_detection?.baseline_id
                        ? `${roles.anomaly_detection.baseline_id} v${roles.anomaly_detection.baseline_version} (median ${roles.anomaly_detection.baseline_median_celsius} °C, z=${roles.anomaly_detection.baseline_score ?? '—'})`
                        : 'Not configured for this machine (using fixed 75 °C rule + start reference)'}
                    </dd>
                  </div>
                  <div>
                    <dt>Flagged</dt>
                    <dd>
                      {roles.anomaly_detection?.flagged_signals?.length
                        ? roles.anomaly_detection.flagged_signals.join(', ')
                        : 'No threshold or variance violations flagged'}
                    </dd>
                  </div>
                </dl>
              </div>
              <div className="role-result">
                <h4>Thermal check note passed to retrieval &amp; Qwen</h4>
                <p>{roles.anomaly_detection?.summary || 'No thermal note recorded.'}</p>
              </div>
            </div>
          )}

          {/* 3. Retrieval */}
          {activeRole === 'retrieval' && (
            <div className="role-output" data-testid="role-panel-retrieval">
              <div className="role-result">
                <h4>Scoped knowledge retrieval</h4>
                <p>{roles.retrieval?.scope_note}</p>
                {(!roles.retrieval?.passages || roles.retrieval.passages.length === 0) && (
                  <p style={{ color: '#fcd34d' }} data-testid="retrieval-empty-note">
                    No approved manual or SOP matched this machine and symptom profile. Upload and approve a manual for
                    this asset if needed.
                  </p>
                )}
                {onOpenManuals && (
                  <button type="button" onClick={onOpenManuals} style={{ marginTop: 8 }}>
                    Open Manuals &amp; SOPs
                  </button>
                )}
              </div>
              <div className="role-result">
                <h4>Retrieved excerpts ({roles.retrieval?.passages?.length || 0})</h4>
                {(roles.retrieval?.passages || []).map((p, idx) => (
                  <div
                    key={p.evidence_id || idx}
                    style={{
                      padding: '8px 10px',
                      marginBottom: 8,
                      borderRadius: 8,
                      background: '#1e1f28',
                      border: '1px solid #ffffff16',
                    }}
                    data-testid={`retrieved-passage-${idx}`}
                  >
                    <div className="retrieved-passage-heading" style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                      <strong>
                        {p.document_title} (v{p.document_revision}) · {p.section_locator}
                      </strong>
                      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                        {p.source_type && (
                          <span style={{ fontSize: 11, padding: '2px 7px', borderRadius: 999, background: '#393543', color: '#decffb' }}>
                            {p.source_type.replaceAll('_', ' ')}
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => openCitation(p.evidence_id, p)}
                          data-testid={`btn-cite-passage-${idx}`}
                        >
                          Read source
                        </button>
                      </div>
                    </div>
                    {p.retrieval_reason && (
                      <p style={{ margin: '4px 0 0', fontSize: 12, color: '#9ee8d8' }} data-testid={`retrieval-reason-${idx}`}>
                        Why retrieved: {p.retrieval_reason}
                      </p>
                    )}
                    <p style={{ margin: '5px 0 0', fontSize: 13 }}>{p.text}</p>
                    <small>Citation ID: <code>{p.evidence_id}</code></small>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 4. Diagnosis (Qwen Call #1) */}
          {activeRole === 'diagnosis' && (
            <div className="role-output" data-testid="role-panel-diagnosis">
              <div className="role-result">
                <h4>Diagnosis (Qwen Call #1)</h4>
                {roles.diagnosis?.status === 'unavailable' ? (
                  <p className="workbench-error">
                    Local Qwen model unavailable. Monitoring, anomaly checks, and retrieval remain saved on investigation{' '}
                    <code>{analysis.job_id}</code>.
                  </p>
                ) : (
                  <dl>
                    <div>
                      <dt>Hypothesis</dt>
                      <dd data-testid="diag-choice"><strong>{roles.diagnosis?.selected_choice}</strong></dd>
                    </div>
                    <div>
                      <dt>Uncertainty</dt>
                      <dd data-testid="diag-uncertainty">
                        {roles.diagnosis?.uncertainty || 'moderate'} — {roles.diagnosis?.uncertainty_reason}
                      </dd>
                    </div>
                    <div>
                      <dt>Evidence</dt>
                      <dd>
                        <code>{roles.diagnosis?.cited_evidence}</code>{' '}
                        {formatCitationTag(roles.diagnosis?.citation) && (
                          <button
                            type="button"
                            onClick={() =>
                              openCitation(
                                formatCitationTag(roles.diagnosis.citation),
                                roles.diagnosis.citation
                              )
                            }
                            data-testid="btn-open-diag-citation"
                          >
                            Read cited source
                          </button>
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt>Model</dt>
                      <dd>{roles.diagnosis?.model} (live · not substitute)</dd>
                    </div>
                  </dl>
                )}
                {roles.diagnosis?.hypotheses?.length > 1 && (
                  <div style={{ marginTop: 10 }}>
                    <strong>Alternative plausible hypotheses:</strong>
                    <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                      {roles.diagnosis.hypotheses.map((h) => (
                        <li key={h.hypothesis_id}>
                          #{h.rank} {h.suspected_cause} ({h.uncertainty}): {h.rationale}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
              <div className="role-result">
                <h4>Model inputs &amp; missing-evidence disclosure</h4>
                <p>
                  <small>Scenario ground-truth labels are never included in options or ledger.</small>
                </p>
                {(roles.diagnosis?.missing_notes || analysis.limitations || []).map((note, i) => (
                  <p key={i} style={{ color: '#fcd34d', fontSize: 13 }}>
                    • {note}
                  </p>
                ))}
                <details>
                  <summary>Ledger passed to Call #1</summary>
                  <dl>
                    {Object.entries(analysis.ledger || {}).map(([k, v]) => (
                      <div key={k}>
                        <dt>{k}</dt>
                        <dd>{v}</dd>
                      </div>
                    ))}
                  </dl>
                </details>
              </div>
            </div>
          )}

          {/* 5. Recommendation (Qwen Call #2) */}
          {activeRole === 'recommendation' && (
            <div className="role-output" data-testid="role-panel-recommendation">
              <div className="role-result">
                <h4>Recommendation (Qwen Call #2)</h4>
                {roles.recommendation?.status === 'unavailable' ? (
                  <p className="workbench-error">Recommendation skipped because Qwen Call #1/Call #2 is offline.</p>
                ) : (
                  <dl>
                    <div>
                      <dt>Next check</dt>
                      <dd data-testid="rec-choice"><strong>{roles.recommendation?.selected_choice}</strong></dd>
                    </div>
                    <div>
                      <dt>Purpose</dt>
                      <dd>{roles.recommendation?.purpose}</dd>
                    </div>
                    <div>
                      <dt>Evidence</dt>
                      <dd>
                        <code>{roles.recommendation?.cited_evidence}</code>{' '}
                        {formatCitationTag(roles.recommendation?.citation) && (
                          <button
                            type="button"
                            onClick={() =>
                              openCitation(
                                formatCitationTag(roles.recommendation.citation),
                                roles.recommendation.citation
                              )
                            }
                            data-testid="btn-open-rec-citation"
                          >
                            Read cited source
                          </button>
                        )}
                      </dd>
                    </div>
                  </dl>
                )}
              </div>
              <div className="role-result">
                <h4>Human verification &amp; review handoff</h4>
                <p>
                  Recommendations are strictly advisory. Open this exact investigation ({analysis.job_id}) to confirm,
                  correct, or mark unresolved and record maintenance outcomes before sharing.
                </p>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 10 }}>
                  {analysis.job_id && onOpenInvestigations && (
                    <button
                      type="button"
                      className="workbench-run"
                      onClick={() =>
                        onOpenInvestigations(analysis.job_id, analysis.machine?.machine_id || machine?.machine_id)
                      }
                    >
                      Open this investigation
                    </button>
                  )}
                  {onOpenSharing && (
                    <button type="button" onClick={onOpenSharing}>
                      Go to Shared Cases
                    </button>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Inline Citation Inspector Card */}
          {(citationDetail.loading || citationDetail.data || citationDetail.error) && (
            <div
              className="role-result"
              style={{ marginTop: 14, border: '1px solid rgba(181, 169, 251, 0.45)' }}
              data-testid="sim-citation-drawer"
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <strong>Source citation inspection · <code>{citationDetail.evidenceId}</code></strong>
                <button
                  type="button"
                  onClick={() => setCitationDetail({ loading: false, evidenceId: null, data: null, error: null })}
                >
                  Close
                </button>
              </div>
              {citationDetail.loading && <p>Resolving citation source…</p>}
              {citationDetail.error && <p className="workbench-error">{citationDetail.error}</p>}
              {citationDetail.data && (
                <div style={{ marginTop: 8 }}>
                  <p>
                    <strong>{citationDetail.data.title}</strong>
                    {citationDetail.data.version ? ` · Revision ${citationDetail.data.version}` : ''}
                    {citationDetail.data.locator ? ` · ${citationDetail.data.locator}` : ''}
                    {' '}({citationDetail.data.status})
                  </p>
                  {citationDetail.data.content ? (
                    <blockquote style={{ margin: '6px 0 0', paddingLeft: 10, borderLeft: '3px solid var(--accent)' }}>
                      {citationDetail.data.content}
                    </blockquote>
                  ) : (
                    <p>{citationDetail.data.limitation || 'Active excerpt withheld for retired revision.'}</p>
                  )}
                </div>
              )}
            </div>
          )}

          {activeRole === 'agent_trace' && (
            <div className="role-output" data-testid="role-panel-agent-trace" style={{ gridTemplateColumns: '1fr' }}>
              <div className="role-result">
                <h4>6-Agent Coordinated Execution Trace</h4>
                <p style={{ fontSize: 13, color: 'var(--quiet)' }}>
                  Stop reason: <code>{analysis.stop_reason || 'resolved_on_initial_pass'}</code> · Bounded handoffs:{' '}
                  <code>{analysis.handoff_count ?? 0} / {analysis.max_handoffs ?? 4}</code>
                </p>
                {(analysis.agent_trace || []).length === 0 ? (
                  <p>No extended handoff steps recorded for this run.</p>
                ) : (
                  <ol style={{ margin: '8px 0 0', paddingLeft: 18, display: 'grid', gap: 8 }}>
                    {analysis.agent_trace.map((st, idx) => (
                      <li key={idx} style={{ fontSize: 13 }}>
                        <strong>Step {st.step_index}: {st.role.replaceAll('_', ' ')}</strong>{' '}
                        <span style={{ color: 'var(--accent)' }}>({st.mode})</span> — {st.action}
                        <div style={{ fontSize: 12, color: 'var(--quiet)' }}>
                          Received: {st.received} → Passed onward: {st.passed_onward}
                        </div>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
