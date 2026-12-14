import React, { useEffect, useMemo, useState } from 'react';
import './ManualsPage.css';

function buildAuthHeaders(sessionToken, includeJson = false) {
  const headers = { Accept: 'application/json' };
  if (includeJson) headers['Content-Type'] = 'application/json';
  const clean = (sessionToken || '').trim();
  if (clean) {
    headers['Authorization'] = clean.toLowerCase().startsWith('bearer ') ? clean : `Bearer ${clean}`;
  }
  return headers;
}

function readFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('Failed to read selected file'));
    reader.onload = () => {
      const result = String(reader.result || '');
      const comma = result.indexOf(',');
      resolve(comma >= 0 ? result.slice(comma + 1) : result);
    };
    reader.readAsDataURL(file);
  });
}

export function ManualsPage({
  apiBaseUrl = '',
  sessionToken = 'token-admin-motorcorp',
  factories: factoriesProp = [],
  equipmentByFactory: equipmentProp = {},
  preselectedFactoryId = '',
  preselectedMachineId = '',
}) {
  const [loadedFactories, setLoadedFactories] = useState([]);
  const [loadedEquipmentByFactory, setLoadedEquipmentByFactory] = useState({});
  const factories = factoriesProp.length > 0 ? factoriesProp : loadedFactories;
  const equipmentByFactory =
    factoriesProp.length > 0 ? equipmentProp : loadedEquipmentByFactory;
  const [manuals, setManuals] = useState([]);
  const [typeFilter, setTypeFilter] = useState('all');
  const [permissions, setPermissions] = useState({ can_author: false, can_approve: false });
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState({ type: null, message: null });

  // Authoring form state
  const [title, setTitle] = useState('');
  const [sourceType, setSourceType] = useState('sop');
  const [revision, setRevision] = useState('1.0');
  const [filename, setFilename] = useState('');
  const [pdfBase64, setPdfBase64] = useState('');
  const [pastedText, setPastedText] = useState('');
  const [selectedFactories, setSelectedFactories] = useState(() =>
    preselectedFactoryId ? [preselectedFactoryId] : []
  );
  const [selectedMachines, setSelectedMachines] = useState(() =>
    preselectedMachineId ? [preselectedMachineId] : []
  );
  const [previewSections, setPreviewSections] = useState([]);
  const [previewPageCount, setPreviewPageCount] = useState(0);
  const [extracting, setExtracting] = useState(false);
  const [savingDraft, setSavingDraft] = useState(false);

  // Edit-in-place (draft) or New-Revision-on-edit (approved) modal state
  const [editingTarget, setEditingTarget] = useState(null); // { mode: 'draft' | 'new-revision', rev }
  const [editTitle, setEditTitle] = useState('');
  const [editRevisionLabel, setEditRevisionLabel] = useState('');
  const [editFactories, setEditFactories] = useState([]);
  const [editMachines, setEditMachines] = useState([]);
  const [editSections, setEditSections] = useState([]);
  const [busyRevisionId, setBusyRevisionId] = useState(null);

  const connectedMachines = useMemo(() => {
    const items = [];
    const seen = new Set();
    factories.forEach((fac) => {
      const eqs = equipmentByFactory[fac.factory_id] || [];
      eqs.forEach((eq) => {
        if (eq.twin_machine_id && !seen.has(eq.twin_machine_id)) {
          seen.add(eq.twin_machine_id);
          items.push({
            machine_id: eq.twin_machine_id,
            display_name: eq.display_name,
            factory_id: fac.factory_id,
            factory_name: fac.display_name,
          });
        }
      });
    });
    return items;
  }, [factories, equipmentByFactory]);

  const machineNameMap = useMemo(() => {
    const map = {};
    connectedMachines.forEach((m) => {
      map[m.machine_id] = m.display_name;
    });
    return map;
  }, [connectedMachines]);

  const factoryNameMap = useMemo(() => {
    const map = {};
    factories.forEach((f) => {
      map[f.factory_id] = f.display_name;
    });
    return map;
  }, [factories]);

  const loadManuals = async () => {
    setLoading(true);
    try {
      const resp = await fetch(`${apiBaseUrl}/v1/manuals`, {
        headers: buildAuthHeaders(sessionToken),
      });
      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setManuals([]);
        setPermissions({ can_author: false, can_approve: false });
        setFeedback({ type: 'error', message: payload.error || 'Unable to load manuals library' });
      } else {
        setManuals(payload.manuals || []);
        setPermissions(payload.permissions || { can_author: false, can_approve: false });
      }
    } catch {
      setFeedback({ type: 'error', message: 'Network error loading Manuals & SOPs' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadManuals();
  }, [apiBaseUrl, sessionToken]);

  useEffect(() => {
    if (factoriesProp.length > 0 || !(sessionToken || '').trim()) return;
    let active = true;
    const loadAssets = async () => {
      try {
        const res = await fetch(`${apiBaseUrl}/v1/factories`, {
          headers: buildAuthHeaders(sessionToken),
        });
        if (!res.ok) return;
        const json = await res.json();
        const facList = Array.isArray(json.factories) ? json.factories : [];
        if (!active) return;
        setLoadedFactories(facList);
        const eqEntries = await Promise.all(
          facList.map(async (fac) => {
            const fRes = await fetch(
              `${apiBaseUrl}/v1/factories/${encodeURIComponent(fac.factory_id)}`,
              { headers: buildAuthHeaders(sessionToken) }
            );
            if (!fRes.ok) return [fac.factory_id, []];
            const fJson = await fRes.json();
            return [fac.factory_id, Array.isArray(fJson.equipment) ? fJson.equipment : []];
          })
        );
        if (!active) return;
        setLoadedEquipmentByFactory(Object.fromEntries(eqEntries));
      } catch {
        // Ignore network errors cleanly; feedback already reports manual fetch status
      }
    };
    loadAssets();
    return () => {
      active = false;
    };
  }, [apiBaseUrl, sessionToken, factoriesProp.length]);

  useEffect(() => {
    if (preselectedFactoryId) {
      setSelectedFactories((prev) => (prev.length ? prev : [preselectedFactoryId]));
    }
    if (preselectedMachineId) {
      setSelectedMachines((prev) => (prev.length ? prev : [preselectedMachineId]));
    }
  }, [preselectedFactoryId, preselectedMachineId]);

  const toggleItem = (setter, id) => {
    setter((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleFileChange = async (e) => {
    const file = e.target.files?.[0];
    setFeedback({ type: null, message: null });
    setPreviewSections([]);
    if (!file) {
      setFilename('');
      setPdfBase64('');
      return;
    }
    try {
      const b64 = await readFileAsBase64(file);
      setFilename(file.name);
      setPdfBase64(b64);
      if (!title.trim()) {
        setTitle(file.name.replace(/\.pdf$/i, '').replace(/[_-]+/g, ' '));
      }
    } catch (err) {
      setFeedback({ type: 'error', message: err.message });
    }
  };

  const handleExtractPreview = async () => {
    setFeedback({ type: null, message: null });
    if (!pdfBase64 && !pastedText.trim()) {
      setFeedback({ type: 'error', message: 'Select a text-based PDF file or paste SOP text first.' });
      return;
    }
    setExtracting(true);
    try {
      const body = pdfBase64
        ? { filename: filename || 'manual.pdf', pdf_base64: pdfBase64 }
        : { filename: filename || '', text: pastedText };
      const resp = await fetch(`${apiBaseUrl}/v1/manuals/extract-preview`, {
        method: 'POST',
        headers: buildAuthHeaders(sessionToken, true),
        body: JSON.stringify(body),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setPreviewSections([]);
        setFeedback({ type: 'error', message: data.error || 'Could not extract readable text from document.' });
        return;
      }
      setPreviewSections(data.sections || []);
      setPreviewPageCount(data.page_count || 1);
      setFeedback({
        type: 'success',
        message: `Extracted ${(data.sections || []).length} section(s) from ${data.page_count || 1} page(s). Review scope and save as draft.`,
      });
    } catch {
      setFeedback({ type: 'error', message: 'Network error while extracting sections.' });
    } finally {
      setExtracting(false);
    }
  };

  const handleSaveDraft = async (e) => {
    e.preventDefault();
    setFeedback({ type: null, message: null });
    if (!title.trim()) {
      setFeedback({ type: 'error', message: 'Enter a clear title for the manual or SOP.' });
      return;
    }
    if (selectedFactories.length === 0 && selectedMachines.length === 0) {
      setFeedback({
        type: 'error',
        message: 'Select at least one applicable factory or specific machine so retrieval stays scoped.',
      });
      return;
    }
    if (previewSections.length === 0 && !pastedText.trim() && !pdfBase64) {
      setFeedback({
        type: 'error',
        message: 'Upload a PDF or paste SOP text and preview extracted sections before saving.',
      });
      return;
    }

    setSavingDraft(true);
    try {
      const payload = {
        title: title.trim(),
        source_type: sourceType,
        revision: revision.trim() || '1.0',
        filename: filename || '',
        applicable_factory_ids: selectedFactories,
        applicable_machine_ids: selectedMachines,
      };
      if (previewSections.length > 0) {
        payload.sections = previewSections;
      } else if (pdfBase64) {
        payload.pdf_base64 = pdfBase64;
      } else {
        payload.text = pastedText;
      }

      const resp = await fetch(`${apiBaseUrl}/v1/manuals`, {
        method: 'POST',
        headers: buildAuthHeaders(sessionToken, true),
        body: JSON.stringify(payload),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setFeedback({ type: 'error', message: data.error || 'Failed to save draft manual.' });
        return;
      }
      setTitle('');
      setFilename('');
      setPdfBase64('');
      setPastedText('');
      setPreviewSections([]);
      setFeedback({
        type: 'success',
        message: `Saved draft "${data.manual.title}" (v${data.manual.revision}). Approve it explicitly before retrieval uses it.`,
      });
      await loadManuals();
    } catch {
      setFeedback({ type: 'error', message: 'Network error saving manual draft.' });
    } finally {
      setSavingDraft(false);
    }
  };

  const handleLifecycleAction = async (revisionId, action) => {
    setFeedback({ type: null, message: null });
    setBusyRevisionId(revisionId);
    try {
      const resp = await fetch(`${apiBaseUrl}/v1/manuals/revisions/${encodeURIComponent(revisionId)}/${action}`, {
        method: 'POST',
        headers: buildAuthHeaders(sessionToken, true),
        body: JSON.stringify({}),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setFeedback({ type: 'error', message: data.error || `Unable to ${action} manual revision.` });
        return;
      }
      setFeedback({
        type: 'success',
        message:
          action === 'approve'
            ? `Approved "${data.manual.title}" (v${data.manual.revision}) for scoped retrieval.`
            : `Retired "${data.manual.title}" (v${data.manual.revision}); it is now excluded from active retrieval.`,
      });
      await loadManuals();
    } catch {
      setFeedback({ type: 'error', message: 'Network error updating manual status.' });
    } finally {
      setBusyRevisionId(null);
    }
  };

  const openEditor = (rev, mode) => {
    setEditingTarget({ mode, rev });
    setEditTitle(rev.title);
    setEditRevisionLabel('');
    setEditFactories(rev.applicable_factory_ids || []);
    setEditMachines(rev.applicable_machine_ids || []);
    setEditSections((rev.passages || []).map((p) => ({ ...p })));
  };

  const handleSaveEditor = async (e) => {
    e.preventDefault();
    if (!editingTarget) return;
    const { mode, rev } = editingTarget;
    setFeedback({ type: null, message: null });
    setBusyRevisionId(rev.revision_id);
    try {
      const endpoint =
        mode === 'draft'
          ? `${apiBaseUrl}/v1/manuals/revisions/${encodeURIComponent(rev.revision_id)}`
          : `${apiBaseUrl}/v1/manuals/revisions/${encodeURIComponent(rev.revision_id)}/new-revision`;
      const method = mode === 'draft' ? 'PUT' : 'POST';
      const resp = await fetch(endpoint, {
        method,
        headers: buildAuthHeaders(sessionToken, true),
        body: JSON.stringify({
          title: editTitle.trim(),
          revision: mode === 'new-revision' && editRevisionLabel.trim() ? editRevisionLabel.trim() : undefined,
          applicable_factory_ids: editFactories,
          applicable_machine_ids: editMachines,
          sections: editSections,
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setFeedback({ type: 'error', message: data.error || 'Could not update manual revision.' });
        return;
      }
      setEditingTarget(null);
      setFeedback({
        type: 'success',
        message:
          mode === 'draft'
            ? `Updated draft v${data.manual.revision}.`
            : `Created new draft revision v${data.manual.revision} (supersedes ${rev.revision} once approved).`,
      });
      await loadManuals();
    } catch {
      setFeedback({ type: 'error', message: 'Network error saving revision.' });
    } finally {
      setBusyRevisionId(null);
    }
  };

  return (
    <section className="manuals-page" data-testid="manuals-page">
      <header className="manuals-header">
        <div>
          <h2>Manuals &amp; SOPs</h2>
          <p>
            Upload text-based PDFs or paste plant procedures, review extracted sections and citations, and assign exact
            factory and machine scopes. Every manual starts as a draft until approved.
          </p>
        </div>
        <span
          className={`manuals-perm-badge ${!permissions.can_author ? 'is-readonly' : ''}`}
          data-testid="manuals-permission-badge"
        >
          {permissions.can_approve
            ? 'Author & approve enabled'
            : permissions.can_author
              ? 'Draft authoring only (approval required)'
              : 'Read-only observer (editing & approval restricted)'}
        </span>
      </header>

      {feedback.message && (
        <div
          className={`manuals-feedback ${feedback.type === 'error' ? 'is-error' : 'is-success'}`}
          role={feedback.type === 'error' ? 'alert' : 'status'}
          data-testid="manuals-feedback"
        >
          {feedback.message}
        </div>
      )}

      <div className="manuals-grid">
        <div className="manuals-card" data-testid="manuals-upload-card">
          <h3>Upload or author new SOP / manual</h3>
          <form className="manuals-form" onSubmit={handleSaveDraft}>
            <div className="manuals-field">
              <label htmlFor="manual-title">Document title</label>
              <input
                id="manual-title"
                data-testid="manual-title-input"
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Coolant Pump Cavitation & Bypass SOP"
              />
            </div>

            <div className="manuals-row-2">
              <div className="manuals-field">
                <label htmlFor="manual-source-type">Document type</label>
                <select
                  id="manual-source-type"
                  value={sourceType}
                  onChange={(e) => setSourceType(e.target.value)}
                >
                  <option value="sop">SOP / Procedure</option>
                  <option value="manual">Maintenance Manual</option>
                  <option value="incident_report">Historical Incident Report</option>
                  <option value="maintenance_log">Maintenance Log</option>
                </select>
              </div>
              <div className="manuals-field">
                <label htmlFor="manual-revision">Revision number</label>
                <input
                  id="manual-revision"
                  data-testid="manual-revision-input"
                  type="text"
                  value={revision}
                  onChange={(e) => setRevision(e.target.value)}
                />
              </div>
            </div>

            <div className="manuals-field">
              <label htmlFor="manual-pdf-file">Upload text-based PDF (or paste text below)</label>
              <div className="manuals-file-box">
                <input
                  id="manual-pdf-file"
                  data-testid="manual-pdf-input"
                  type="file"
                  accept=".pdf,application/pdf"
                  onChange={handleFileChange}
                />
                {filename && (
                  <button
                    type="button"
                    className="manuals-btn-secondary"
                    onClick={() => {
                      setFilename('');
                      setPdfBase64('');
                      setPreviewSections([]);
                    }}
                  >
                    Clear file ({filename})
                  </button>
                )}
              </div>
            </div>

            <div className="manuals-field">
              <label htmlFor="manual-raw-text">Or paste SOP text</label>
              <textarea
                id="manual-raw-text"
                data-testid="manual-raw-text"
                rows={4}
                value={pastedText}
                onChange={(e) => {
                  setPastedText(e.target.value);
                  if (pdfBase64) setPdfBase64('');
                }}
                placeholder="§6.4 Plate Exchanger & Glycol Pump Overheating&#10;Temperature above 75 °C on coolant pump drive indicates suction strainer clogging..."
              />
            </div>

            <fieldset className="manuals-fieldset">
              <legend>Applies to factory sites</legend>
              <div className="manuals-check-grid">
                {factories.map((fac) => (
                  <label key={fac.factory_id} className="manuals-check-item">
                    <input
                      type="checkbox"
                      checked={selectedFactories.includes(fac.factory_id)}
                      onChange={() => toggleItem(setSelectedFactories, fac.factory_id)}
                      data-testid={`scope-factory-${fac.factory_id}`}
                    />
                    <span>{fac.display_name}</span>
                  </label>
                ))}
              </div>
            </fieldset>

            <fieldset className="manuals-fieldset">
              <legend>Applies exclusively to checked machine(s)</legend>
              <p className="ir-meta-note" style={{ margin: 0 }}>
                Check specific machine(s) to restrict retrieval strictly to those twins (unselected machines in the same
                organization cannot retrieve it). Leave all machines unchecked to cover entire selected factory.
              </p>
              <div className="manuals-check-grid">
                {connectedMachines.map((m) => (
                  <label key={m.machine_id} className="manuals-check-item">
                    <input
                      type="checkbox"
                      checked={selectedMachines.includes(m.machine_id)}
                      onChange={() => toggleItem(setSelectedMachines, m.machine_id)}
                      data-testid={`scope-machine-${m.machine_id}`}
                    />
                    <span>
                      {m.display_name} ({m.factory_name})
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>

            <div className="manuals-actions">
              <button
                type="button"
                className="manuals-btn-secondary"
                onClick={handleExtractPreview}
                disabled={extracting}
                data-testid="btn-extract-preview"
              >
                {extracting ? 'Extracting…' : 'Extract & preview sections'}
              </button>
              <button
                type="submit"
                className="manuals-btn-primary"
                disabled={savingDraft}
                data-testid="btn-save-draft"
              >
                {savingDraft ? 'Saving draft…' : 'Save as draft'}
              </button>
            </div>
          </form>

          {previewSections.length > 0 && (
            <div style={{ marginTop: 14 }} data-testid="manuals-extract-preview">
              <h4>
                Extracted section preview ({previewSections.length} sections · {previewPageCount} page(s))
              </h4>
              <div className="manuals-preview-list">
                {previewSections.map((sec, idx) => (
                  <div key={idx} className="manuals-section-item">
                    <div className="manuals-section-top">
                      <strong>{sec.heading}</strong>
                      <span className="manuals-locator">{sec.section_locator}</span>
                    </div>
                    <p style={{ margin: 0, fontSize: 13 }}>{sec.text}</p>
                    {sec.channel_tags?.length > 0 && (
                      <div className="manuals-chip-row">
                        {sec.channel_tags.map((t) => (
                          <span key={t} className="manuals-chip">
                            {t}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="manuals-card" data-testid="manuals-library-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, alignItems: 'center', marginBottom: 10 }}>
            <h3 style={{ margin: 0 }}>Knowledge library &amp; revision history</h3>
            <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }} role="group" aria-label="Filter by document type">
              {[
                ['all', 'All'],
                ['sop', 'SOPs'],
                ['manual', 'Manuals'],
                ['incident_report', 'Incident reports'],
                ['maintenance_log', 'Maintenance logs'],
              ].map(([id, lbl]) => (
                <button
                  key={id}
                  type="button"
                  className={typeFilter === id ? 'manuals-btn-primary' : 'manuals-btn-secondary'}
                  style={{ padding: '4px 10px', fontSize: 12 }}
                  data-testid={`filter-doc-${id}`}
                  onClick={() => setTypeFilter(id)}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>
          {loading ? (
            <p className="ir-meta-note">Loading document library…</p>
          ) : manuals.length === 0 ? (
            <p className="ir-meta-note">No manuals uploaded yet in this organization.</p>
          ) : (
            <div className="manuals-library-list">
              {manuals
                .filter((rev) => {
                  if (typeFilter === 'all') return true;
                  const norm = rev.source_type === 'procedure' ? 'sop' : rev.source_type === 'internal_guidance' ? 'manual' : rev.source_type;
                  return norm === typeFilter;
                })
                .map((rev) => {
                const factoryLabels = (rev.applicable_factory_ids || []).map((fid) => factoryNameMap[fid] || fid);
                const machineLabels = (rev.applicable_machine_ids || []).map((mid) => machineNameMap[mid] || mid);
                return (
                  <article
                    key={rev.revision_id}
                    className="manuals-rev-card"
                    data-testid={`manual-rev-${rev.revision_id}`}
                  >
                    <div className="manuals-rev-head">
                      <div>
                        <h4 className="manuals-rev-title">
                          {rev.title} · <span className="manuals-locator">v{rev.revision}</span>
                        </h4>
                        <div className="manuals-chip-row" style={{ marginTop: 5 }}>
                          <span className={`manuals-chip is-${rev.status}`} data-testid={`status-${rev.revision_id}`}>
                            {rev.status.toUpperCase()}
                          </span>
                          <span className="manuals-chip">
                            {rev.source_type_label || rev.source_type?.replaceAll('_', ' ')}
                          </span>
                          {rev.source_filename && <span className="manuals-chip">{rev.source_filename}</span>}
                          {rev.supersedes_revision_id && (
                            <span className="manuals-chip">Supersedes {rev.supersedes_revision_id}</span>
                          )}
                        </div>
                      </div>
                      <div className="manuals-actions">
                        {rev.status === 'draft' && (
                          <>
                            <button
                              type="button"
                              className="manuals-btn-secondary"
                              onClick={() => openEditor(rev, 'draft')}
                              data-testid={`btn-edit-draft-${rev.revision_id}`}
                            >
                              Edit draft
                            </button>
                            <button
                              type="button"
                              className="manuals-btn-approve"
                              disabled={busyRevisionId === rev.revision_id}
                              onClick={() => handleLifecycleAction(rev.revision_id, 'approve')}
                              data-testid={`btn-approve-${rev.revision_id}`}
                            >
                              {busyRevisionId === rev.revision_id ? 'Approving…' : 'Approve for retrieval'}
                            </button>
                          </>
                        )}
                        {rev.status === 'approved' && (
                          <>
                            <button
                              type="button"
                              className="manuals-btn-secondary"
                              onClick={() => openEditor(rev, 'new-revision')}
                              data-testid={`btn-new-rev-${rev.revision_id}`}
                            >
                              Edit as new revision
                            </button>
                            <button
                              type="button"
                              className="manuals-btn-secondary"
                              disabled={busyRevisionId === rev.revision_id}
                              onClick={() => handleLifecycleAction(rev.revision_id, 'retire')}
                              data-testid={`btn-retire-${rev.revision_id}`}
                            >
                              Retire
                            </button>
                          </>
                        )}
                      </div>
                    </div>

                    <div className="manuals-chip-row">
                      {machineLabels.length > 0 ? (
                        machineLabels.map((lbl) => (
                          <span key={lbl} className="manuals-chip">
                            Machine: {lbl}
                          </span>
                        ))
                      ) : factoryLabels.length > 0 ? (
                        factoryLabels.map((lbl) => (
                          <span key={lbl} className="manuals-chip">
                            Factory-wide: {lbl}
                          </span>
                        ))
                      ) : (
                        <span className="manuals-chip">Organization-wide</span>
                      )}
                    </div>

                    {editingTarget?.rev?.revision_id === rev.revision_id && (
                      <form
                        onSubmit={handleSaveEditor}
                        className="manuals-form"
                        style={{ padding: 10, background: '#1e1f27', borderRadius: 9 }}
                        data-testid={`editor-${rev.revision_id}`}
                      >
                        <strong>
                          {editingTarget.mode === 'draft'
                            ? `Edit draft v${rev.revision}`
                            : `Create new draft revision (from v${rev.revision})`}
                        </strong>
                        <div className="manuals-row-2">
                          <div className="manuals-field">
                            <label>Title</label>
                            <input
                              type="text"
                              value={editTitle}
                              onChange={(e) => setEditTitle(e.target.value)}
                            />
                          </div>
                          {editingTarget.mode === 'new-revision' && (
                            <div className="manuals-field">
                              <label>New revision label (optional, auto-increments if blank)</label>
                              <input
                                type="text"
                                value={editRevisionLabel}
                                onChange={(e) => setEditRevisionLabel(e.target.value)}
                                placeholder="e.g. 2.0"
                              />
                            </div>
                          )}
                        </div>
                        {editSections.map((sec, idx) => (
                          <div key={idx} className="manuals-section-item">
                            <div className="manuals-row-2">
                              <input
                                type="text"
                                value={sec.heading}
                                onChange={(e) =>
                                  setEditSections((prev) =>
                                    prev.map((item, i) => (i === idx ? { ...item, heading: e.target.value } : item))
                                  )
                                }
                              />
                              <input
                                type="text"
                                value={sec.section_locator}
                                onChange={(e) =>
                                  setEditSections((prev) =>
                                    prev.map((item, i) =>
                                      i === idx ? { ...item, section_locator: e.target.value } : item
                                    )
                                  )
                                }
                              />
                            </div>
                            <textarea
                              rows={3}
                              value={sec.text}
                              onChange={(e) =>
                                setEditSections((prev) =>
                                  prev.map((item, i) => (i === idx ? { ...item, text: e.target.value } : item))
                                )
                              }
                            />
                          </div>
                        ))}
                        <div className="manuals-actions">
                          <button type="submit" className="manuals-btn-primary" data-testid="btn-save-revision-edit">
                            {editingTarget.mode === 'draft' ? 'Save draft changes' : 'Create new draft revision'}
                          </button>
                          <button
                            type="button"
                            className="manuals-btn-secondary"
                            onClick={() => setEditingTarget(null)}
                          >
                            Cancel
                          </button>
                        </div>
                      </form>
                    )}

                    <details open={rev.status !== 'retired'}>
                      <summary style={{ fontSize: 13, color: 'var(--accent)', cursor: 'pointer' }}>
                        Sections ({(rev.passages || []).length})
                        {rev.approved_by ? ` · Approved by ${rev.approved_by}` : ''}
                      </summary>
                      <div className="manuals-preview-list" style={{ marginTop: 8 }}>
                        {(rev.passages || []).map((pas) => (
                          <div key={pas.passage_id} className="manuals-section-item">
                            <div className="manuals-section-top">
                              <strong>{pas.heading}</strong>
                              <span className="manuals-locator">{pas.section_locator}</span>
                            </div>
                            <p style={{ margin: 0, fontSize: 13 }}>{pas.text}</p>
                            <small style={{ color: 'var(--quiet)' }}>
                              Citation ID: <code>doc:{rev.revision_id}:{pas.passage_id}</code>
                            </small>
                          </div>
                        ))}
                      </div>
                    </details>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
