import React, { useState, useEffect, useRef } from 'react';
import './KnowledgeSharing.css';

function authHeaders(sessionToken, isJson = false) {
  const headers = { Accept: 'application/json' };
  if (isJson) headers['Content-Type'] = 'application/json';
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

const makeCaseKey = (caseId, version) => `${caseId || ''}::${version || '1.0'}`;

function resolveCaseSelection(casesList, targetId, targetVersion, currentKey = '') {
  if (targetId) {
    const match = casesList.find(
      (c) => c.case_id === targetId && (!targetVersion || c.version === targetVersion)
    );
    if (match) {
      return { key: makeCaseKey(match.case_id, match.version), missing: false };
    }
    return { key: '', missing: true };
  }
  if (currentKey && casesList.some((c) => makeCaseKey(c.case_id, c.version) === currentKey)) {
    return { key: currentKey, missing: false };
  }
  if (casesList.length > 0) {
    return { key: makeCaseKey(casesList[0].case_id, casesList[0].version), missing: false };
  }
  return { key: '', missing: false };
}

export function KnowledgeSharing({
  sessionToken,
  apiBaseUrl = '',
  selectedMachineId = '',
  refreshSignal = 0,
  initialCaseId = null,
  initialCaseVersion = null,
}) {
  const cleanToken = (sessionToken || '').trim();
  const [loaded, setLoaded] = useState({
    sessionToken: null,
    localCases: [],
    publications: [],
    examples: null,
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [nonce, setNonce] = useState(0);

  // Sharing preview modal/panel state
  const [selectedCaseId, setSelectedCaseId] = useState('');
  const [audienceScope, setAudienceScope] = useState('all_participants');
  const [allowedTenantsText, setAllowedTenantsText] = useState('');
  const [preview, setPreview] = useState(null);
  const [feedback, setFeedback] = useState({ type: null, message: null });

  const reqRef = useRef(0);
  const isMatch = loaded.sessionToken === cleanToken;
  const localCases = isMatch ? loaded.localCases : [];
  const publications = isMatch ? loaded.publications : [];
  const exchangeExamples = isMatch ? loaded.examples : null;
  const selectedCaseObj =
    localCases.find((c) => makeCaseKey(c.case_id, c.version) === selectedCaseId) || null;

  useEffect(() => {
    if (!isMatch || !initialCaseId) return;
    const resolved = resolveCaseSelection(localCases, initialCaseId, initialCaseVersion);
    setSelectedCaseId(resolved.key);
    setPreview(null);
    if (resolved.missing) {
      setFeedback({
        type: 'error',
        message: `Reviewed case ${initialCaseId}${initialCaseVersion ? ` (v${initialCaseVersion})` : ''} is not available or eligible for sharing. Please select an available case manually.`,
      });
    }
  }, [isMatch, initialCaseId, initialCaseVersion, localCases]);

  useEffect(() => {
    const reqId = ++reqRef.current;
    const controller = new AbortController();

    setLoaded({ sessionToken: null, localCases: [], publications: [], examples: null });
    setPreview(null);
    setSelectedCaseId('');
    setFeedback({ type: null, message: null });
    setError(null);

    if (!cleanToken) {
      setLoading(false);
      return () => controller.abort();
    }

    setLoading(true);
    const loadAll = async () => {
      try {
        const reqs = [
          safeFetch(`${apiBaseUrl}/v1/local-cases`, {
            method: 'GET',
            headers: authHeaders(cleanToken),
            signal: controller.signal,
          }),
          safeFetch(`${apiBaseUrl}/v1/publications`, {
            method: 'GET',
            headers: authHeaders(cleanToken),
            signal: controller.signal,
          }),
        ];
        if (selectedMachineId) {
          reqs.push(
            safeFetch(
              `${apiBaseUrl}/v1/exchange/examples?machine_id=${encodeURIComponent(selectedMachineId)}`,
              {
                method: 'GET',
                headers: authHeaders(cleanToken),
                signal: controller.signal,
              }
            ).catch(() => null)
          );
        }
        const [resLocal, resPubs, resEx] = await Promise.all(reqs);
        if (reqRef.current !== reqId) return;
        if (!resLocal.ok || !resPubs.ok) {
          setError('Exchange portal unavailable or authentication denied');
          setLoading(false);
          return;
        }
        const [dLocal, dPubs, dEx] = await Promise.all([
          resLocal.json(),
          resPubs.json(),
          resEx && resEx.ok ? resEx.json().catch(() => null) : Promise.resolve(null),
        ]);
        if (reqRef.current !== reqId) return;
        const casesList = Array.isArray(dLocal.local_cases) ? dLocal.local_cases : [];
        const pubsList = Array.isArray(dPubs.publications) ? dPubs.publications : [];
        setLoaded({
          sessionToken: cleanToken,
          localCases: casesList,
          publications: pubsList,
          examples: dEx,
        });
        const resolved = resolveCaseSelection(casesList, initialCaseId, initialCaseVersion);
        setSelectedCaseId(resolved.key);
        if (resolved.missing) {
          setPreview(null);
          setFeedback({
            type: 'error',
            message: `Reviewed case ${initialCaseId}${initialCaseVersion ? ` (v${initialCaseVersion})` : ''} is not available or eligible for sharing. Please select an available case manually.`,
          });
        }
        setLoading(false);
      } catch (err) {
        if (reqRef.current !== reqId) return;
        if (err && err.name === 'AbortError') return;
        setError('Unable to load exchange portal');
        setLoading(false);
      }
    };
    loadAll();
    return () => controller.abort();
  }, [cleanToken, apiBaseUrl, nonce, refreshSignal, selectedMachineId]);

  const handleGeneratePreview = async (e) => {
    e.preventDefault();
    if (!selectedCaseObj) {
      setFeedback({
        type: 'error',
        message: 'Select an eligible reviewed case before generating a preview.',
      });
      return;
    }
    setFeedback({ type: null, message: null });
    setPreview(null);

    const allowedList =
      audienceScope === 'allowlist'
        ? allowedTenantsText
            .split(',')
            .map((t) => t.trim())
            .filter(Boolean)
        : [];

    const resp = await safeFetch(
      `${apiBaseUrl}/v1/cases/${encodeURIComponent(selectedCaseObj.case_id)}/publication-previews`,
      {
        method: 'POST',
        headers: authHeaders(cleanToken, true),
        body: JSON.stringify({
          version: selectedCaseObj.version,
          audience_scope: audienceScope,
          allowed_tenant_ids: allowedList,
        }),
      }
    );
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      setFeedback({ type: 'error', message: data.error || 'Failed to generate preview' });
      return;
    }
    setPreview(data.preview);
    setFeedback({
      type: 'info',
      message: 'Minimized sharing preview generated. Inspect excluded fields before approval.',
    });
  };

  const handleApprovePublish = async () => {
    if (!preview) return;
    setFeedback({ type: null, message: null });
    const resp = await safeFetch(
      `${apiBaseUrl}/v1/cases/${encodeURIComponent(preview.source_case_id)}/publications`,
      {
        method: 'POST',
        headers: authHeaders(cleanToken, true),
        body: JSON.stringify({
          preview_id: preview.preview_id,
          preview_digest: preview.preview_digest,
        }),
      }
    );
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      setFeedback({ type: 'error', message: data.error || 'Failed to publish shared case' });
      return;
    }
    setPreview(null);
    setFeedback({
      type: 'success',
      message: `Published immutable exchange case ${data.publication.case_id} v${data.publication.version}.`,
    });
    setNonce((n) => n + 1);
  };

  const handleWithdraw = async (caseId, version) => {
    setFeedback({ type: null, message: null });
    const resp = await safeFetch(
      `${apiBaseUrl}/v1/publications/${encodeURIComponent(caseId)}/withdrawals`,
      {
        method: 'POST',
        headers: authHeaders(cleanToken, true),
        body: JSON.stringify({ version, reason: 'Withdrawn by organization publisher' }),
      }
    );
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      setFeedback({ type: 'error', message: data.error || 'Withdrawal failed' });
      return;
    }
    setFeedback({
      type: 'success',
      message: `Withdrew ${caseId} v${version} from active exchange.`,
    });
    setNonce((n) => n + 1);
  };

  return (
    <section
      className="knowledge-sharing"
      data-testid="knowledge-sharing"
      aria-label="Controlled Cross-Tenant Knowledge Exchange"
    >
      <header className="ks-header">
        <div>
          <h2>Case exchange</h2>
          <p className="ks-sub">
            Choose a reviewed case, check its audience, and approve the exact version to share.
          </p>
        </div>
        <button
          type="button"
          className="ks-btn-sec"
          data-testid="ks-refresh-btn"
          onClick={() => setNonce((n) => n + 1)}
        >
          Refresh
        </button>
      </header>

      {loading && <p data-testid="ks-loading">Loading exchange records...</p>}
      {!loading && error && (
        <div className="ks-alert ks-alert-err" role="alert" data-testid="ks-error">
          {error}
        </div>
      )}

      {feedback.message && (
        <div
          className={`ks-alert ks-alert-${feedback.type || 'info'}`}
          role="status"
          data-testid="ks-feedback"
        >
          {feedback.message}
        </div>
      )}

      {!loading && !error && (
        <div className="ks-grid">
          <div className="ks-card">
            <h3>Prepare a case</h3>
            {localCases.length === 0 ? (
              <p className="ks-sub" data-testid="ks-no-local-cases">
                Your first shareable case starts with an engineer’s review. Confirm or correct a finding in Investigations to add it here.
              </p>
            ) : (
              <form method="POST" onSubmit={handleGeneratePreview} className="ks-form">
                <label htmlFor="ks-case-select">Reviewed case</label>
                <select
                  id="ks-case-select"
                  value={selectedCaseId}
                  onChange={(e) => { setPreview(null); setSelectedCaseId(e.target.value); }}
                >
                  {!selectedCaseId && (
                    <option value="">Select a reviewed case...</option>
                  )}
                  {localCases.map((c) => {
                    const key = makeCaseKey(c.case_id, c.version);
                    return (
                      <option key={`${c.case_id}:${c.version}`} value={key}>
                        {c.case_id} v{c.version} — {c.confirmed_cause}
                      </option>
                    );
                  })}
                </select>

                <label htmlFor="ks-audience-select">Who can see this?</label>
                <select
                  id="ks-audience-select"
                  value={audienceScope}
                  onChange={(e) => { setPreview(null); setAudienceScope(e.target.value); }}
                >
                  <option value="all_participants">All exchange participants</option>
                  <option value="allowlist">Selected organizations</option>
                  <option value="private_hold">My organization only</option>
                </select>

                {audienceScope === 'allowlist' && (
                  <>
                    <label htmlFor="ks-allowed-tenants">Allowed Tenant IDs (comma-separated)</label>
                    <input
                      id="ks-allowed-tenants"
                      type="text"
                      value={allowedTenantsText}
                      onChange={(e) => { setPreview(null); setAllowedTenantsText(e.target.value); }}
                      placeholder="org_foreign_corp"
                    />
                  </>
                )}

                <button
                  type="submit"
                  className="ks-btn-prim"
                  data-testid="ks-preview-btn"
                  disabled={!selectedCaseObj}
                >
                  Preview case
                </button>
              </form>
            )}

            {preview && (
              <div className="ks-preview-box" data-testid="ks-preview-box">
                <h4>Sharing preview</h4>
                <p>
                  <strong>Cause:</strong> {preview.payload.confirmed_cause} ·{' '}
                  <strong>Regime:</strong> {preview.payload.operating_regime}
                </p>
                <p>
                  <strong>Signature:</strong> {preview.payload.fault_signature}
                </p>
                <p className="ks-sub">
                  <strong>Excluded Private Fields:</strong> {preview.excluded_fields.join(', ')}
                </p>
                <button
                  type="button"
                  className="ks-btn-prim"
                  data-testid="ks-publish-btn"
                  onClick={handleApprovePublish}
                >
                  Approve and publish
                </button>
              </div>
            )}
          </div>

          <div className="ks-card">
            <h3>Publication register <span>{publications.length}</span></h3>
            {publications.length === 0 ? (
              <p className="ks-sub">No published cases are visible to this account.</p>
            ) : (
              <ul className="ks-pub-list" data-testid="ks-pub-list">
                {publications.map((p) => (
                  <li key={`${p.case_id}:${p.version}`} className="ks-pub-item">
                    <div className="ks-pub-head">
                      <strong>
                        {p.case_id} v{p.version}
                      </strong>
                      <span className={`ks-status ks-status-${p.status}`}>{p.status}</span>
                    </div>
                    <p>
                      Cause: <strong>{p.confirmed_cause}</strong> · Alias: <code>{p.source_alias}</code> · Audience: {p.audience_scope}
                    </p>
                    <p className="ks-sub">{p.fault_signature}</p>
                    {p.status === 'published' && (
                      <button
                        type="button"
                        className="ks-btn-warn"
                        data-testid={`ks-withdraw-${p.case_id}-${p.version}`}
                        onClick={() => handleWithdraw(p.case_id, p.version)}
                      >
                        Withdraw version
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}

      {!loading && exchangeExamples && (
        <div
          className="ks-grid"
          style={{ marginTop: 14 }}
          data-testid="ks-compatibility-comparison"
        >
          <div className="ks-card" data-testid="ks-helped-examples">
            <h3>
              Compatible Precedents · {exchangeExamples.machine_name}{' '}
              <span>{exchangeExamples.helped_examples?.length || 0}</span>
            </h3>
            <p className="ks-sub">
              Shared partner cases whose asset type and measurements match this machine cleanly:
            </p>
            {(exchangeExamples.helped_examples || []).length === 0 ? (
              <p className="ks-sub">No compatible external precedents admitted for this asset yet.</p>
            ) : (
              <ul className="ks-pub-list">
                {exchangeExamples.helped_examples.map((ex) => (
                  <li key={`${ex.case_id}:${ex.version}`} className="ks-pub-item">
                    <div className="ks-pub-head">
                      <strong>{ex.confirmed_cause?.replaceAll('_', ' ')} ({ex.source_alias})</strong>
                      <span className="ks-status ks-status-published">Admitted</span>
                    </div>
                    <p>{ex.plain_reason}</p>
                    {ex.action && <p className="ks-sub">Prior intervention: {ex.action} → {ex.outcome_summary}</p>}
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="ks-card" data-testid="ks-withheld-examples">
            <h3>
              Withheld to Prevent Misdiagnosis{' '}
              <span>{exchangeExamples.withheld_examples?.length || 0}</span>
            </h3>
            <p className="ks-sub">
              Near-match shared cases automatically withheld because this machine lacks required signals:
            </p>
            {(exchangeExamples.withheld_examples || []).length === 0 ? (
              <p className="ks-sub">No shared candidates withheld for this asset.</p>
            ) : (
              <ul className="ks-pub-list">
                {exchangeExamples.withheld_examples.map((ex) => (
                  <li key={`${ex.case_id}:${ex.version}`} className="ks-pub-item">
                    <div className="ks-pub-head">
                      <strong>{ex.confirmed_cause?.replaceAll('_', ' ')} ({ex.source_alias})</strong>
                      <span className="ks-status ks-status-withdrawn">Withheld</span>
                    </div>
                    <p>{ex.plain_reason}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

export default KnowledgeSharing;
