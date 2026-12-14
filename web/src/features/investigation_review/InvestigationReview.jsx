import React, { useState, useEffect, useRef } from 'react';
import './InvestigationReview.css';

function buildAuthHeaders(sessionToken, includeJson = false) {
  const headers = { Accept: 'application/json' };
  if (includeJson) {
    headers['Content-Type'] = 'application/json';
  }
  const clean = (sessionToken || '').trim();
  if (clean) {
    headers['Authorization'] = clean.toLowerCase().startsWith('bearer ')
      ? clean
      : `Bearer ${clean}`;
  }
  return headers;
}

async function safeFetch(url, options) {
  try {
    return await fetch(url, options);
  } catch (err) {
    if (err instanceof TypeError && String(err).includes('AbortSignal')) {
      const { signal: _ignored, ...rest } = options || {};
      return await fetch(url, rest);
    }
    throw err;
  }
}

const REVIEW_STATUS_LABELS = {
  awaiting_review: 'Needs review',
  reviewed_confirmed: 'Confirmed',
  reviewed_corrected: 'Corrected',
  reviewed_unresolved: 'Unresolved',
};

const INCIDENT_LABELS = {
  rpm: 'Speed',
  temperature: 'Temperature',
  vibration: 'Vibration',
  current: 'Current',
};

export function InvestigationReview({
  machineId,
  sessionToken,
  apiBaseUrl = '',
  initialJobId = null,
  onReviewSubmitted,
  onOpenKnowledgeSharing,
  onOpenReport,
}) {
  const cleanMachineId = (machineId || '').trim();
  const cleanSessionToken = (sessionToken || '').trim();

  const [loadedState, setLoadedState] = useState({
    machineId: null,
    sessionToken: null,
    investigations: null,
  });
  const [section, setSection] = useState('evidence');
  const [selectedJobId, setSelectedJobId] = useState(initialJobId || null);

  useEffect(() => {
    if (initialJobId) {
      setSelectedJobId(initialJobId);
      setSection('evidence');
    }
  }, [initialJobId]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [refreshNonce, setRefreshNonce] = useState(0);

  // Citation inspector state scoped to active selection
  const [citationState, setCitationState] = useState({
    machineId: null,
    sessionToken: null,
    evidenceId: null,
    loading: false,
    data: null,
    error: null,
  });

  // Engineer review form state (not nested inside any other form)
  const [decision, setDecision] = useState('confirmed');
  const [correctedCause, setCorrectedCause] = useState('');
  const [rationale, setRationale] = useState('');
  const [reviewTouched, setReviewTouched] = useState(false);
  const [reviewSubmitting, setReviewSubmitting] = useState(false);
  const [reviewFeedback, setReviewFeedback] = useState({ type: null, message: null });

  // Intervention outcome form state
  const [interventionTaken, setInterventionTaken] = useState('');
  const [observedResult, setObservedResult] = useState('');
  const [resolvedFault, setResolvedFault] = useState(true);
  const [outcomeTouched, setOutcomeTouched] = useState(false);
  const [outcomeSubmitting, setOutcomeSubmitting] = useState(false);
  const [outcomeFeedback, setOutcomeFeedback] = useState({ type: null, message: null });

  const activeRequestIdRef = useRef(0);
  const citationRequestIdRef = useRef(0);

  const isSelectionMatch =
    loadedState.investigations !== null &&
    loadedState.machineId === cleanMachineId &&
    loadedState.sessionToken === cleanSessionToken;

  const investigations = isSelectionMatch ? loadedState.investigations : null;

  const activeJob =
    investigations && investigations.length > 0
      ? investigations.find((j) => j.job_id === selectedJobId) || investigations[0]
      : null;

  const isCitationMatch =
    citationState.machineId === cleanMachineId &&
    citationState.sessionToken === cleanSessionToken &&
    citationState.evidenceId !== null;

  useEffect(() => {
    const reqId = ++activeRequestIdRef.current;
    const ControllerClass =
      (typeof globalThis !== 'undefined' && globalThis.AbortController) || AbortController;
    const controller = new ControllerClass();

    // Clear previous tenant/machine data & forms immediately upon selection change
    setLoadedState({ machineId: null, sessionToken: null, investigations: null });
    setSelectedJobId(null);
    setSection('evidence');
    setError(null);
    setCitationState({
      machineId: null,
      sessionToken: null,
      evidenceId: null,
      loading: false,
      data: null,
      error: null,
    });
    setReviewFeedback({ type: null, message: null });
    setOutcomeFeedback({ type: null, message: null });
    setReviewTouched(false);
    setOutcomeTouched(false);
    setRationale('');
    setCorrectedCause('');
    setInterventionTaken('');
    setObservedResult('');

    if (!cleanMachineId) {
      setLoading(false);
      setError('Machine identifier required');
      return () => controller.abort();
    }

    setLoading(true);
    const loadInvestigations = async () => {
      try {
        const url = `${apiBaseUrl}/v1/machines/${encodeURIComponent(cleanMachineId)}/investigations`;
        const resp = await safeFetch(url, {
          method: 'GET',
          headers: buildAuthHeaders(cleanSessionToken),
          signal: controller.signal,
        });
        if (activeRequestIdRef.current !== reqId) return;

        if (!resp.ok) {
          setLoadedState({ machineId: null, sessionToken: null, investigations: null });
          let errMsg = 'Investigations not found or access denied';
          try {
            const payload = await resp.json();
            if (payload && payload.error) errMsg = payload.error;
          } catch {
            // Retain generic message
          }
          if (activeRequestIdRef.current === reqId) {
            setError(errMsg);
            setLoading(false);
          }
          return;
        }

        const data = await resp.json();
        if (activeRequestIdRef.current !== reqId) return;
        const list = Array.isArray(data.investigations) ? data.investigations : [];
        setLoadedState({
          machineId: cleanMachineId,
          sessionToken: cleanSessionToken,
          investigations: list,
        });
        if (list.length > 0) {
          setSelectedJobId((prev) => {
            if (initialJobId && list.some((item) => item.job_id === initialJobId)) {
              return initialJobId;
            }
            return prev && list.some((item) => item.job_id === prev) ? prev : list[0].job_id;
          });
        }
        setError(null);
        setLoading(false);
      } catch (err) {
        if (activeRequestIdRef.current !== reqId) return;
        if (err && err.name === 'AbortError') return;
        setLoadedState({ machineId: null, sessionToken: null, investigations: null });
        setError('Investigations unavailable');
        setLoading(false);
      }
    };

    loadInvestigations();
    return () => controller.abort();
  }, [cleanMachineId, cleanSessionToken, apiBaseUrl, refreshNonce]);

  const handleInspectCitation = async (evidenceId) => {
    const reqId = ++citationRequestIdRef.current;
    setCitationState({
      machineId: cleanMachineId,
      sessionToken: cleanSessionToken,
      evidenceId,
      loading: true,
      data: null,
      error: null,
    });
    try {
      const url = `${apiBaseUrl}/v1/evidence/${encodeURIComponent(evidenceId)}`;
      const resp = await safeFetch(url, {
        method: 'GET',
        headers: buildAuthHeaders(cleanSessionToken),
      });
      if (citationRequestIdRef.current !== reqId) return;
      if (!resp.ok) {
        let msg = 'Citation unavailable or access denied';
        try {
          const errPayload = await resp.json();
          if (errPayload && errPayload.error) msg = errPayload.error;
        } catch {
          // Keep default message
        }
        setCitationState({
          machineId: cleanMachineId,
          sessionToken: cleanSessionToken,
          evidenceId,
          loading: false,
          data: null,
          error: msg,
        });
        return;
      }
      const data = await resp.json();
      if (citationRequestIdRef.current !== reqId) return;
      setCitationState({
        machineId: cleanMachineId,
        sessionToken: cleanSessionToken,
        evidenceId,
        loading: false,
        data,
        error: null,
      });
    } catch {
      if (citationRequestIdRef.current !== reqId) return;
      setCitationState({
        machineId: cleanMachineId,
        sessionToken: cleanSessionToken,
        evidenceId,
        loading: false,
        data: null,
        error: 'Failed to load citation details',
      });
    }
  };

  const handleSubmitReview = async (e) => {
    e.preventDefault();
    if (!activeJob) return;
    setReviewTouched(true);
    setReviewFeedback({ type: null, message: null });

    const cleanRationale = rationale.trim();
    const cleanCorrected = correctedCause.trim();
    if (!cleanRationale) {
      setReviewFeedback({ type: 'error', message: 'Review rationale is required.' });
      return;
    }
    if (decision === 'corrected' && !cleanCorrected) {
      setReviewFeedback({ type: 'error', message: 'A specific corrected cause is required.' });
      return;
    }

    setReviewSubmitting(true);
    try {
      const url = `${apiBaseUrl}/v1/investigations/${encodeURIComponent(activeJob.job_id)}/reviews`;
      const bodyPayload = {
        decision,
        rationale: cleanRationale,
      };
      if (decision === 'corrected') {
        bodyPayload.corrected_cause = cleanCorrected;
      }

      const resp = await safeFetch(url, {
        method: 'POST',
        headers: buildAuthHeaders(cleanSessionToken, true),
        body: JSON.stringify(bodyPayload),
      });
      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setReviewFeedback({
          type: 'error',
          message: payload.error || 'Unable to record engineer review',
        });
        setReviewSubmitting(false);
        return;
      }

      if (payload.investigation) {
        setLoadedState((prev) => ({
          ...prev,
          investigations: (prev.investigations || []).map((item) =>
            item.job_id === activeJob.job_id ? payload.investigation : item
          ),
        }));
      }
      setRationale('');
      setCorrectedCause('');
      setReviewTouched(false);
      setReviewFeedback({
        type: 'success',
        message: `Review saved (${payload.review?.decision || decision}).`,
      });
      setReviewSubmitting(false);
      if (onReviewSubmitted) onReviewSubmitted(payload);
    } catch {
      setReviewFeedback({ type: 'error', message: 'Network error submitting engineer review.' });
      setReviewSubmitting(false);
    }
  };

  const handleSubmitOutcome = async (e) => {
    e.preventDefault();
    if (!activeJob) return;
    setOutcomeTouched(true);
    setOutcomeFeedback({ type: null, message: null });

    const cleanAction = interventionTaken.trim();
    const cleanResult = observedResult.trim();
    if (!cleanAction || !cleanResult) {
      setOutcomeFeedback({
        type: 'error',
        message: 'Both intervention taken and observed result are required.',
      });
      return;
    }

    setOutcomeSubmitting(true);
    try {
      const url = `${apiBaseUrl}/v1/investigations/${encodeURIComponent(activeJob.job_id)}/outcomes`;
      const resp = await safeFetch(url, {
        method: 'POST',
        headers: buildAuthHeaders(cleanSessionToken, true),
        body: JSON.stringify({
          intervention_taken: cleanAction,
          observed_result: cleanResult,
          resolved_fault: resolvedFault,
        }),
      });
      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setOutcomeFeedback({
          type: 'error',
          message: payload.error || 'Unable to record intervention outcome',
        });
        setOutcomeSubmitting(false);
        return;
      }

      if (payload.investigation) {
        setLoadedState((prev) => ({
          ...prev,
          investigations: (prev.investigations || []).map((item) =>
            item.job_id === activeJob.job_id ? payload.investigation : item
          ),
        }));
      }
      setInterventionTaken('');
      setObservedResult('');
      setOutcomeTouched(false);
      setOutcomeFeedback({
        type: 'success',
        message: 'Intervention outcome recorded and versioned.',
      });
      setOutcomeSubmitting(false);
    } catch {
      setOutcomeFeedback({ type: 'error', message: 'Network error recording outcome.' });
      setOutcomeSubmitting(false);
    }
  };

  const orig = activeJob?.original_finding || null;
  const reviewState = activeJob?.human_review || null;
  const externalState = activeJob?.external_case_assessment || null;
  const ledgerById = Object.fromEntries(
    ((orig && orig.evidence_ledger) || []).map((item) => [item.evidence_id, item])
  );
  const hasRationaleError = reviewTouched && !rationale.trim();
  const hasCorrectedError = reviewTouched && decision === 'corrected' && !correctedCause.trim();
  const hasOutcomeActionError = outcomeTouched && !interventionTaken.trim();
  const hasOutcomeResultError = outcomeTouched && !observedResult.trim();

  return (
    <section
      className="investigation-review"
      data-testid="investigation-review"
      aria-label="Diagnostic Investigations and Engineer Review"
    >
      <header className="ir-header">
        <div className="ir-header-row">
          <div>
            <h2 className="ir-title">Case files</h2>
            <p className="ir-subtitle">
              Open a saved finding to inspect its evidence or record an engineer’s decision.
            </p>
          </div>
          <button
            type="button"
            className="ir-btn-secondary"
            data-testid="ir-refresh-btn"
            onClick={() => setRefreshNonce((n) => n + 1)}
            disabled={loading || !cleanMachineId}
          >
            {loading ? 'Refreshing...' : 'Refresh'}
          </button>
        </div>
      </header>

      {loading && (
        <div className="ir-banner ir-banner-loading" role="status" data-testid="ir-loading">
          Loading investigations for {cleanMachineId}...
        </div>
      )}

      {!loading && error && (
        <div className="ir-banner ir-banner-error" role="alert" data-testid="ir-error">
          {error}
        </div>
      )}

      {!loading && !error && investigations && investigations.length === 0 && (
        <div className="ir-banner ir-banner-empty" data-testid="ir-empty">
          No diagnostic investigations recorded for this machine yet.
        </div>
      )}

      {!loading && !error && activeJob && (
        <div className="ir-body">
          <div className="ir-job-tabs" role="tablist" aria-label="Machine investigations">
            {investigations.map((item) => {
              const selected = item.job_id === activeJob.job_id;
              return (
                <button
                  key={item.job_id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  data-testid={`ir-job-tab-${item.job_id}`}
                  className={`ir-job-tab ${selected ? 'is-selected' : ''}`}
                  onClick={() => {
                    setSelectedJobId(item.job_id);
                    setSection('evidence');
                    citationRequestIdRef.current += 1;
                    setCitationState({ machineId: null, sessionToken: null, evidenceId: null });
                    setRationale(''); setCorrectedCause(''); setDecision('confirmed');
                    setInterventionTaken(''); setObservedResult(''); setResolvedFault(true);
                    setReviewTouched(false); setOutcomeTouched(false);
                    setReviewFeedback({ type: null, message: null });
                    setOutcomeFeedback({ type: null, message: null });
                  }}
                >
                  <span className="ir-tab-id">{INCIDENT_LABELS[item.context?.channel] || 'Machine'} investigation</span>
                  <span className={`ir-badge ir-badge-${item.status}`}>{REVIEW_STATUS_LABELS[item.status] || item.status.replaceAll('_', ' ')}</span>
                </button>
              );
            })}
          </div>

          <div className="case-section-nav" role="group" aria-label="Case file sections">
            <button type="button" aria-pressed={section==='evidence'} onClick={()=>setSection('evidence')}>Finding & evidence</button>
            <button type="button" aria-pressed={section==='review'} onClick={()=>setSection('review')}>Engineer review</button>
          </div>
          <div className="ir-grid">
            {/* Column 1: Immutable Original Finding + Evidence Ledger + External Assessment */}
            <div className="ir-panel" hidden={section!=='evidence'}>
              <div className="ir-section-card" data-testid="ir-original-finding">
                <div className="ir-card-header-row">
                  <h3>1. What happened &amp; 2. AI Suspected cause</h3>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                    <span className="ir-badge">AI Interpretation · Advisory</span>
                    <span
                      className={`ir-badge ir-badge-uncertainty-${orig.uncertainty}`}
                      data-testid="ir-uncertainty"
                    >
                      Uncertainty: {orig.uncertainty}
                    </span>
                  </div>
                </div>
                <p className="ir-leading-cause" data-testid="ir-leading-cause">
                  <strong>Suspected cause:</strong>{' '}
                  {orig.leading_cause ? orig.leading_cause.replaceAll('_', ' ') : 'unresolved (human inspection required)'}
                </p>
                {orig.uncertainty_reason && (
                  <p className="ir-reason-text">{orig.uncertainty_reason}</p>
                )}
                {onOpenReport && (
                  <p style={{ margin: '6px 0' }}>
                    <button
                      type="button"
                      className="ir-btn-secondary"
                      data-testid="ir-open-report-btn"
                      onClick={() => onOpenReport(activeJob.job_id)}
                    >
                      Open maintenance report
                    </button>
                  </p>
                )}

                {orig.hypotheses && orig.hypotheses.length > 0 && (
                  <div className="ir-subblock">
                    <h4>Possible causes</h4>
                    <ul className="ir-list">
                      {orig.hypotheses.map((hyp) => (
                        <li key={hyp.hypothesis_id} className="ir-list-item">
                          <div className="ir-item-head">
                            <strong>{hyp.suspected_cause}</strong>
                            <span className="ir-score">
                              Support: {Math.round((hyp.support_score || 0) * 100)}%
                            </span>
                            <span className="ir-cit-status">
                              {hyp.citation_validation_status}
                            </span>
                          </div>
                          <p>{hyp.rationale}</p>
                          {hyp.missing_measurements && hyp.missing_measurements.length > 0 && (
                            <p className="ir-missing-warn" data-testid="ir-missing-measurements">
                              Missing measurements: {hyp.missing_measurements.join(', ')}
                            </p>
                          )}
                          {hyp.conflicting_evidence_ids && hyp.conflicting_evidence_ids.length > 0 && (
                            <p className="ir-meta-note" data-testid="ir-conflicting-evidence">
                              Conflicting / contradicting evidence: {hyp.conflicting_evidence_ids.join(', ')}
                            </p>
                          )}
                          {hyp.supporting_evidence_ids && hyp.supporting_evidence_ids.length > 0 && (
                            <div className="ir-citations-row">
                              {hyp.supporting_evidence_ids.map((eid) => {
                                const entry = ledgerById[eid];
                                const targetRef = (entry && entry.source_ref) || eid;
                                const isResolvable =
                                  !entry ||
                                  entry.source_type === 'observation' ||
                                  entry.source_type === 'document_passage' ||
                                  entry.source_type === 'local_case' ||
                                  entry.source_type === 'shared_case';
                                return isResolvable ? (
                                  <button
                                    key={eid}
                                    type="button"
                                    className="ir-citation-chip"
                                    data-testid={`ir-cite-${eid}`}
                                    title={entry ? `${entry.title}: ${entry.excerpt}` : eid}
                                    onClick={() => handleInspectCitation(targetRef)}
                                  >
                                    Inspect {eid}
                                  </button>
                                ) : (
                                  <span
                                    key={eid}
                                    className="ir-badge"
                                    data-testid={`ir-cite-${eid}`}
                                    title={entry ? `${entry.title}: ${entry.excerpt}` : eid}
                                  >
                                    {eid}: {entry.title}
                                  </span>
                                );
                              })}
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {orig.recommendations && orig.recommendations.length > 0 && (
                  <div className="ir-subblock">
                    <h4>Suggested next steps</h4>
                    <ul className="ir-list">
                      {orig.recommendations.map((rec) => (
                        <li key={rec.recommendation_id} className="ir-list-item">
                          <div className="ir-item-head">
                            <strong>{rec.action_summary}</strong>
                            <span className="ir-safety-tag">{rec.safety_class}</span>
                          </div>
                          <p className="ir-meta-note">
                            {rec.requires_human_approval
                              ? 'Requires explicit engineer authorization before execution.'
                              : ''}
                          </p>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {orig.limitations && orig.limitations.length > 0 && (
                  <div className="ir-subblock">
                    <h4>Limits of this finding</h4>
                    <ul className="ir-limitations-list">
                      {orig.limitations.map((lim, i) => (
                        <li key={i}>{lim}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              <details className="ir-section-card ir-context-disclosure" data-testid="ir-context-card">
                <summary>Technical details</summary>
                <dl className="ir-dl">
                  <div><dt>Investigation ID</dt><dd>{activeJob.job_id}</dd></div>
                  <div><dt>AI Model / Prompt</dt><dd><code>{orig.model_version || 'n/a'}</code> ({orig.prompt_version || 'v1'})</dd></div>
                  {orig.stop_reason && <div><dt>Workflow stop reason</dt><dd><code>{orig.stop_reason}</code></dd></div>}
                  <div>
                    <dt>Measurement / run</dt>
                    <dd>
                      {activeJob.context.channel} ({activeJob.context.run_scope})
                    </dd>
                  </div>
                  <div>
                    <dt>Reading source / profile</dt>
                    <dd data-testid="ir-provenance">
                      {activeJob.context.source_provenance || 'unknown'} · v
                      {activeJob.context.profile_version || 'unset'}
                    </dd>
                  </div>
                  <div>
                    <dt>Baseline</dt>
                    <dd>
                      {activeJob.context.baseline_id
                        ? `${activeJob.context.baseline_id} v${activeJob.context.baseline_version}`
                        : 'None linked'}
                    </dd>
                  </div>
                  <div>
                    <dt>Observations</dt>
                    <dd>{activeJob.context.observations_count} readings</dd>
                  </div>
                  {(orig.evidence_ledger || []).some((e) => e.source_type === 'document_passage') && (
                    <div>
                      <dt>Document citations</dt>
                      <dd data-testid="ir-doc-revisions">
                        {(orig.evidence_ledger || [])
                          .filter((e) => e.source_type === 'document_passage')
                          .map((e) => `${e.title} (v${e.version || '?'}) · ${e.locator} [${e.source_ref}]`)
                          .join(' | ')}
                      </dd>
                    </div>
                  )}
                  {(orig.agent_trace || []).length > 0 && (
                    <div>
                      <dt>Multi-agent steps</dt>
                      <dd>{orig.agent_trace.map((st) => `${st.step_index}.${st.role}`).join(' → ')}</dd>
                    </div>
                  )}
                </dl>
              </details>

              <div className="ir-section-card" data-testid="ir-external-assessment">
                <h3>Shared evidence · {(externalState?.mode || 'local only').replaceAll('_', ' ')}</h3>
                {externalState?.pool_id && (
                  <p className="ir-meta-note">
                    Pool: <code>{externalState.pool_id}</code>
                    {externalState.policy_version ? ` · Policy ${externalState.policy_version}` : ''}
                    {` · Admitted ${externalState.admitted_count || 0} / Withheld ${externalState.withheld_count || 0}`}
                  </p>
                )}
                {externalState?.fallback_reason && (
                  <p className="ir-meta-note">{externalState.fallback_reason}</p>
                )}
                {externalState && externalState.decisions && externalState.decisions.length > 0 && (
                  <ul className="ir-list">
                    {externalState.decisions.map((d, idx) => (
                      <li key={idx} className="ir-list-item">
                        <strong>
                          {d.case_id} v{d.case_version}
                        </strong>{' '}
                        — {d.status} ({d.plain_reason || d.reason || `score ${d.score}`})
                        {d.failed_checks && d.failed_checks.length > 0 && (
                          <div className="ir-missing-warn">
                            Failed checks: {d.failed_checks.join(', ')}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {isCitationMatch && (
                <div className="ir-section-card ir-citation-inspector" data-testid="ir-citation-inspector">
                  <h3>Evidence Citation Inspector: {citationState.evidenceId}</h3>
                  {citationState.loading && <p>Resolving citation...</p>}
                  {citationState.error && (
                    <p className="ir-inline-error" role="alert">
                      {citationState.error}
                    </p>
                  )}
                  {citationState.data && (
                    <div>
                      <p>
                        <strong>Status:</strong> {citationState.data.status} ·{' '}
                        <strong>Type:</strong> {citationState.data.source_type}
                      </p>
                      {citationState.data.title && (
                        <p>
                          <strong>Title:</strong> {citationState.data.title}
                        </p>
                      )}
                      {citationState.data.content && (
                        <blockquote className="ir-quote">{citationState.data.content}</blockquote>
                      )}
                      {citationState.data.limitation && (
                        <p className="ir-meta-note">{citationState.data.limitation}</p>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Column 2: Human Review Decision, History & Outcomes */}
            <div className="ir-panel" hidden={section!=='review'}>
              <div className="ir-section-card" data-testid="ir-review-summary">
                <div className="ir-card-header-row">
                  <h3>4. Engineer’s decision</h3>
                  <span className="ir-badge">Authoritative Human Sign-off</span>
                </div>
                <p data-testid="ir-current-decision">
                  <strong>Current Decision:</strong> {reviewState.current_decision}
                  {reviewState.final_cause ? ` (${reviewState.final_cause})` : ''}
                </p>
                {reviewState.validated_local_case_id ? (
                  <p className="ir-meta-note" data-testid="ir-promoted-case">
                    Promoted Local Case: <code>{reviewState.validated_local_case_id}</code> v
                    {reviewState.validated_local_case_version}
                  </p>
                ) : (
                  <p className="ir-meta-note">
                    No validated local case promoted yet (unresolved findings stay excluded).
                  </p>
                )}
              </div>

              {/* Form 1: Engineer Review */}
              <form
                className="ir-section-card ir-form"
                method="POST"
                aria-labelledby="review-form-heading"
                data-testid="ir-review-form"
                onSubmit={handleSubmitReview}
                noValidate
              >
                <h3 id="review-form-heading">Review this finding</h3>

                <fieldset className="ir-fieldset">
                  <legend>Review Outcome Decision</legend>
                  <div className="ir-radio-group">
                    <div className="ir-radio-option">
                      <input
                        type="radio"
                        id="dec-confirmed"
                        name="decision"
                        value="confirmed"
                        checked={decision === 'confirmed'}
                        onChange={() => setDecision('confirmed')}
                      />
                      <label htmlFor="dec-confirmed">Confirm leading diagnosis</label>
                    </div>
                    <div className="ir-radio-option">
                      <input
                        type="radio"
                        id="dec-corrected"
                        name="decision"
                        value="corrected"
                        checked={decision === 'corrected'}
                        onChange={() => setDecision('corrected')}
                      />
                      <label htmlFor="dec-corrected">Correct root cause</label>
                    </div>
                    <div className="ir-radio-option">
                      <input
                        type="radio"
                        id="dec-unresolved"
                        name="decision"
                        value="unresolved"
                        checked={decision === 'unresolved'}
                        onChange={() => setDecision('unresolved')}
                      />
                      <label htmlFor="dec-unresolved">Mark unresolved</label>
                    </div>
                  </div>
                </fieldset>

                {decision === 'corrected' && (
                  <div className="ir-field">
                    <label htmlFor="corrected-cause-input">
                      Corrected Root Cause <span aria-hidden="true">*</span>
                    </label>
                    <input
                      type="text"
                      id="corrected-cause-input"
                      name="corrected_cause"
                      value={correctedCause}
                      onChange={(e) => setCorrectedCause(e.target.value)}
                      onBlur={() => setReviewTouched(true)}
                      aria-invalid={hasCorrectedError ? 'true' : undefined}
                      aria-describedby={hasCorrectedError ? 'corrected-cause-err' : undefined}
                      placeholder="e.g., mechanical_overload"
                      required
                    />
                    {hasCorrectedError && (
                      <span id="corrected-cause-err" className="ir-field-error">
                        Provide a specific corrected cause.
                      </span>
                    )}
                  </div>
                )}

                <div className="ir-field">
                  <label htmlFor="review-rationale-input">
                    Engineering Rationale <span aria-hidden="true">*</span>
                  </label>
                  <textarea
                    id="review-rationale-input"
                    name="rationale"
                    rows={3}
                    value={rationale}
                    onChange={(e) => setRationale(e.target.value)}
                    onBlur={() => setReviewTouched(true)}
                    aria-invalid={hasRationaleError ? 'true' : undefined}
                    aria-describedby={hasRationaleError ? 'review-rationale-err' : undefined}
                    required
                  />
                  {hasRationaleError && (
                    <span id="review-rationale-err" className="ir-field-error">
                      Engineering rationale cannot be empty.
                    </span>
                  )}
                </div>

                {reviewFeedback.message && (
                  <div
                    className={`ir-feedback ir-feedback-${reviewFeedback.type}`}
                    role={reviewFeedback.type === 'error' ? 'alert' : 'status'}
                    aria-live="polite"
                    data-testid="ir-review-feedback"
                  >
                    {reviewFeedback.message}
                  </div>
                )}

                <button
                  type="submit"
                  className="ir-btn-primary"
                  data-testid="ir-submit-review-btn"
                  disabled={reviewSubmitting}
                >
                  {reviewSubmitting ? 'Saving Review...' : 'Save decision'}
                </button>
              </form>

              {/* Form 2: Intervention & Observed Outcome */}
              <form
                className="ir-section-card ir-form"
                method="POST"
                aria-labelledby="outcome-form-heading"
                data-testid="ir-outcome-form"
                onSubmit={handleSubmitOutcome}
                noValidate
              >
                <h3 id="outcome-form-heading">Maintenance outcome</h3>

                <div className="ir-field">
                  <label htmlFor="intervention-input">
                    Maintenance Intervention Taken <span aria-hidden="true">*</span>
                  </label>
                  <input
                    type="text"
                    id="intervention-input"
                    name="intervention_taken"
                    value={interventionTaken}
                    onChange={(e) => setInterventionTaken(e.target.value)}
                    onBlur={() => setOutcomeTouched(true)}
                    aria-invalid={hasOutcomeActionError ? 'true' : undefined}
                    required
                  />
                </div>

                <div className="ir-field">
                  <label htmlFor="observed-result-input">
                    Observed Post-Intervention Result <span aria-hidden="true">*</span>
                  </label>
                  <input
                    type="text"
                    id="observed-result-input"
                    name="observed_result"
                    value={observedResult}
                    onChange={(e) => setObservedResult(e.target.value)}
                    onBlur={() => setOutcomeTouched(true)}
                    aria-invalid={hasOutcomeResultError ? 'true' : undefined}
                    required
                  />
                </div>

                <div className="ir-checkbox-row">
                  <input
                    type="checkbox"
                    id="resolved-fault-checkbox"
                    name="resolved_fault"
                    checked={resolvedFault}
                    onChange={(e) => setResolvedFault(e.target.checked)}
                  />
                  <label htmlFor="resolved-fault-checkbox">Fault resolved by intervention</label>
                </div>

                {outcomeFeedback.message && (
                  <div
                    className={`ir-feedback ir-feedback-${outcomeFeedback.type}`}
                    role={outcomeFeedback.type === 'error' ? 'alert' : 'status'}
                    aria-live="polite"
                    data-testid="ir-outcome-feedback"
                  >
                    {outcomeFeedback.message}
                  </div>
                )}

                <button
                  type="submit"
                  className="ir-btn-secondary"
                  data-testid="ir-submit-outcome-btn"
                  disabled={outcomeSubmitting}
                >
                  {outcomeSubmitting ? 'Saving Outcome...' : 'Save outcome'}
                </button>
              </form>

              {/* Chronological History */}
              <div className="ir-section-card" data-testid="ir-history-card">
                <h3>Review history</h3>
                {reviewState.reviews.length === 0 ? (
                  <p className="ir-meta-note">No engineer reviews submitted yet.</p>
                ) : (
                  <ol className="ir-history-list" data-testid="ir-review-history">
                    {reviewState.reviews.map((rev) => (
                      <li key={rev.review_id}>
                        <strong>{rev.decision}</strong>
                        {rev.final_cause ? ` (${rev.final_cause})` : ''} by{' '}
                        <code>{rev.reviewer_user_id}</code> — {rev.rationale}
                      </li>
                    ))}
                  </ol>
                )}

                {reviewState.outcomes.length > 0 && (
                  <div className="ir-subblock">
                    <h4>Intervention Outcomes</h4>
                    <ol className="ir-history-list" data-testid="ir-outcome-history">
                      {reviewState.outcomes.map((out) => (
                        <li key={out.outcome_id}>
                          <strong>{out.intervention_taken}</strong> → {out.observed_result} (
                          {out.resolved_fault ? 'Resolved' : 'Ongoing'})
                        </li>
                      ))}
                    </ol>
                  </div>
                )}

                {reviewState.validated_local_case_id && (
                  <div style={{ marginTop: 12, display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    <span className="ir-meta-note">
                      Eligible local case: <code>{reviewState.validated_local_case_id}</code> (v
                      {reviewState.validated_local_case_version})
                    </span>
                    {onOpenKnowledgeSharing && (
                      <button
                        type="button"
                        className="ir-btn-secondary"
                        onClick={() =>
                          onOpenKnowledgeSharing({
                            caseId: reviewState.validated_local_case_id,
                            version: reviewState.validated_local_case_version || null,
                          })
                        }
                        data-testid="ir-open-sharing-btn"
                      >
                        Prepare sharing preview →
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

export default InvestigationReview;
