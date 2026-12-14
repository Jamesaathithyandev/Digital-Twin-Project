import React, { useEffect, useState } from 'react';
import { FactoryOverview } from '../features/factory_overview/FactoryOverview';
import { InvestigationReview } from '../features/investigation_review';
import { KnowledgeSharing } from '../features/knowledge_sharing';
import { ManualsPage } from '../features/manuals_sops';
import { SimulationDemo } from '../features/simulation_demo/SimulationDemo';
import { AssistantPage } from '../features/assistant/AssistantPage';
import { ReportsPage } from '../features/reports/ReportsPage';
import { Icon } from './Icon';
import './App.css';
import './Studio.css';
import './Workspaces.css';
import { PresenterGuide } from './PresenterGuide';

const PRESET_LABELS = {
  'token-admin-motorcorp': 'MotorCorp Admin',
  'token-viewer-motorcorp': 'MotorCorp Viewer',
  'token-admin-foreign': 'ForeignCorp Admin',
  'token-admin-empty': 'EmptyCorp Admin',
  'invalid-token-xyz': 'Invalid Session',
};

function authHeaders(sessionToken) {
  const headers = { Accept: 'application/json' };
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

export function App() {
  // Active runtime session token stays in memory only (never localStorage/URLs)
  const [sessionInput, setSessionInput] = useState('token-admin-motorcorp');
  const [activeSessionToken, setActiveSessionToken] = useState('token-admin-motorcorp');
  const [activeView, setActiveView] = useState('overview');
  const [sessionDrawerOpen, setSessionDrawerOpen] = useState(false);

  // Connected twin machine tracked across overview -> investigations without leaking cross-session state
  const [authorizedMachines, setAuthorizedMachines] = useState([]);
  const [selectedInvestigationMachineId, setSelectedInvestigationMachineId] = useState(null);
  const [targetInvestigationJobId, setTargetInvestigationJobId] = useState(null);
  const [targetShareCase, setTargetShareCase] = useState(null);
  const [exchangeRefreshSignal, setExchangeRefreshSignal] = useState(0);

  // Keep authorized machines synced cleanly for Investigations view and preset switches
  useEffect(() => {
    const clean = (activeSessionToken || '').trim();
    const controller = new AbortController();
    setAuthorizedMachines([]);
    setSelectedInvestigationMachineId(null);

    if (!clean) {
      return () => controller.abort();
    }

    const loadMachines = async () => {
      try {
        const res = await safeFetch('/v1/machines', {
          method: 'GET',
          headers: authHeaders(clean),
          signal: controller.signal,
        });
        if (!res.ok) {
          setAuthorizedMachines([]);
          setSelectedInvestigationMachineId(null);
          return;
        }
        const json = await res.json();
        const list = Array.isArray(json.machines) ? json.machines : [];
        setAuthorizedMachines(list);
        setSelectedInvestigationMachineId((prev) => {
          if (prev && list.some((m) => m.machine_id === prev)) return prev;
          return list[0]?.machine_id || null;
        });
      } catch (err) {
        if (err && err.name === 'AbortError') return;
        setAuthorizedMachines([]);
      }
    };

    loadMachines();
    return () => controller.abort();
  }, [activeSessionToken]);

  const handleApplySession = (e) => {
    e.preventDefault();
    const clean = sessionInput.trim();
    if (clean !== activeSessionToken) {
      setActiveSessionToken(clean);
      setSelectedInvestigationMachineId(null);
      setTargetInvestigationJobId(null);
      setTargetShareCase(null);
    }
  };

  const handleSelectPreset = (token) => {
    setSessionInput(token);
    setActiveSessionToken(token);
    setSelectedInvestigationMachineId(null);
    setTargetInvestigationJobId(null);
    setTargetShareCase(null);
  };

  const handleActiveTwinChange = (twinMachineId) => {
    if (twinMachineId) {
      setSelectedInvestigationMachineId(twinMachineId);
    }
  };

  const handleJumpToInvestigations = (twinMachineId, jobId = null) => {
    if (twinMachineId) {
      setSelectedInvestigationMachineId(twinMachineId);
    }
    setTargetInvestigationJobId(jobId || null);
    setActiveView('investigations');
  };

  const handleJumpToAssistant = (twinMachineId, jobId = null) => {
    if (twinMachineId) {
      setSelectedInvestigationMachineId(twinMachineId);
    }
    if (jobId !== undefined) {
      setTargetInvestigationJobId(jobId);
    }
    setActiveView('assistant');
  };

  const handleJumpToReports = (jobId = null, twinMachineId = null) => {
    if (twinMachineId) {
      setSelectedInvestigationMachineId(twinMachineId);
    }
    if (jobId) {
      setTargetInvestigationJobId(jobId);
    }
    setActiveView('reports');
  };

  const activeSessionName =
    PRESET_LABELS[activeSessionToken] ||
    (activeSessionToken ? 'Custom Session' : 'No Active Session');

  return (
    <div className="app-shell">
      <div className="app-frame">
        <header className="app-topbar">
          <div className="app-brand">
            <h1 className="app-brand-title">
              <svg aria-hidden="true" viewBox="0 0 30 32" width="27" height="30" fill="currentColor"><path d="M2 23C1 16 5 9 14 4c-5 6-6 11-5 17l1 7c-4 0-7-2-8-5Zm11 3C10 17 16 8 25 2c-5 7-6 13-5 20l1 7c-4 1-7 0-8-3Zm9-1c-1-5 2-9 7-14-2 7-2 12-1 16-2 1-4 0-6-2Z" /></svg>
              {{
                overview: 'Factory Overview',
                manuals: 'Knowledge Library',
                simulation: 'Fault & Replay Simulation',
                investigations: 'Investigations',
                assistant: 'Ask About This Machine',
                reports: 'Maintenance Reports',
                exchange: 'Shared Cases',
                guide: 'Demo Guide',
              }[activeView]}
            </h1>
          </div>

          <div className="app-nav-group">
            {selectedInvestigationMachineId && (
              <span className="topbar-context-pill" data-testid="topbar-machine-context">
                {authorizedMachines.find((m) => m.machine_id === selectedInvestigationMachineId)?.display_name ||
                  selectedInvestigationMachineId}
              </span>
            )}
            {activeView !== 'assistant' && selectedInvestigationMachineId && (
              <button
                type="button"
                className="launch-simulation"
                onClick={() => handleJumpToAssistant(selectedInvestigationMachineId)}
                data-testid="topbar-ask-machine"
              >
                <Icon name="chat" size={14} /> Ask about this machine
              </button>
            )}
            {activeView !== 'simulation' && <button type="button" className="launch-simulation" onClick={() => setActiveView('simulation')}><Icon name="play" size={14} /> Run simulation</button>}
            <button
              type="button"
              title="Demo account settings"
              aria-label="Demo account settings"
              className="session-toggle-btn"
              data-testid="btn-toggle-session-panel"
              aria-expanded={sessionDrawerOpen}
              aria-controls="session-settings-panel"
              onClick={() => setSessionDrawerOpen((open) => !open)}
            >
              <Icon name="user" size={19} />
            </button>
          </div>
        </header>

        <nav className="app-nav" aria-label="Primary sections">
          <span className="nav-group-label" aria-hidden="true">Ops</span>
          <button
            type="button"
            className={`nav-tab-btn ${activeView === 'overview' ? 'is-active' : ''}`}
            data-testid="nav-factory-overview"
            aria-current={activeView === 'overview' ? 'page' : undefined}
            onClick={() => setActiveView('overview')}
          >
            <span className="nav-symbol" aria-hidden="true"><Icon name="factory" /></span>
            <span>Factory</span>
          </button>
          <button
            type="button"
            className={`nav-tab-btn ${activeView === 'simulation' ? 'is-active' : ''}`}
            data-testid="nav-simulation-demo"
            aria-current={activeView === 'simulation' ? 'page' : undefined}
            onClick={() => setActiveView('simulation')}
          >
            <span className="nav-symbol" aria-hidden="true"><Icon name="play" /></span>
            <span>Simulation</span>
          </button>
          <button
            type="button"
            className={`nav-tab-btn ${activeView === 'investigations' ? 'is-active' : ''}`}
            data-testid="nav-investigations"
            aria-current={activeView === 'investigations' ? 'page' : undefined}
            onClick={() => setActiveView('investigations')}
          >
            <span className="nav-symbol" aria-hidden="true"><Icon name="search" /></span>
            <span>Investigations</span>
          </button>
          <span className="nav-group-label" aria-hidden="true">KB</span>
          <button
            type="button"
            className={`nav-tab-btn ${activeView === 'manuals' ? 'is-active' : ''}`}
            data-testid="nav-manuals"
            aria-current={activeView === 'manuals' ? 'page' : undefined}
            onClick={() => setActiveView('manuals')}
          >
            <span className="nav-symbol" aria-hidden="true"><Icon name="manuals" /></span>
            <span>Knowledge library</span>
          </button>
          <button
            type="button"
            className={`nav-tab-btn ${activeView === 'exchange' ? 'is-active' : ''}`}
            data-testid="nav-knowledge-exchange"
            aria-current={activeView === 'exchange' ? 'page' : undefined}
            onClick={() => {
              setTargetShareCase(null);
              setActiveView('exchange');
            }}
          >
            <span className="nav-symbol" aria-hidden="true"><Icon name="cases" /></span>
            <span>Shared cases</span>
          </button>
          <span className="nav-group-label" aria-hidden="true">Tools</span>
          <button
            type="button"
            className={`nav-tab-btn ${activeView === 'assistant' ? 'is-active' : ''}`}
            data-testid="nav-assistant"
            aria-current={activeView === 'assistant' ? 'page' : undefined}
            onClick={() => setActiveView('assistant')}
          >
            <span className="nav-symbol" aria-hidden="true"><Icon name="chat" /></span>
            <span>Assistant</span>
          </button>
          <button
            type="button"
            className={`nav-tab-btn ${activeView === 'reports' ? 'is-active' : ''}`}
            data-testid="nav-reports"
            aria-current={activeView === 'reports' ? 'page' : undefined}
            onClick={() => setActiveView('reports')}
          >
            <span className="nav-symbol" aria-hidden="true"><Icon name="report" /></span>
            <span>Reports</span>
          </button>
          <button type="button" className={`nav-tab-btn ${activeView === 'guide' ? 'is-active' : ''}`} data-testid="nav-demo-guide" aria-current={activeView === 'guide' ? 'page' : undefined} onClick={() => setActiveView('guide')}>
            <span className="nav-symbol"><Icon name="layers" /></span><span>Demo guide</span>
          </button>
        </nav>

        {sessionDrawerOpen && (
          <section
            id="session-settings-panel"
            className="session-drawer"
            aria-label="Session and demo settings"
            data-testid="session-settings-panel"
          >
            <div className="session-drawer-head">
              <h2 className="session-drawer-title">Demo settings</h2>
              <span className="session-drawer-note">
                Current account: {activeSessionName}
              </span>
            </div>

            <form onSubmit={handleApplySession} className="session-form">
              <div className="session-field">
                <label htmlFor="input-session-token">Session token</label>
                <input
                  id="input-session-token"
                  data-testid="input-session-token"
                  type="password"
                  autoComplete="off"
                  value={sessionInput}
                  onChange={(e) => setSessionInput(e.target.value)}
                  placeholder="Bearer <token> or raw session token"
                />
              </div>
              <button
                type="submit"
                className="session-apply-btn"
                data-testid="btn-apply-session"
              >
                Apply Session
              </button>
            </form>

            <div className="session-presets-row">
              <span className="presets-label">Try another demo account</span>
              <button
                type="button"
                className={`preset-pill-btn ${activeSessionToken === 'token-admin-motorcorp' ? 'is-active' : ''}`}
                data-testid="preset-motorcorp"
                onClick={() => handleSelectPreset('token-admin-motorcorp')}
              >
                MotorCorp Admin
              </button>
              <button
                type="button"
                className={`preset-pill-btn ${activeSessionToken === 'token-viewer-motorcorp' ? 'is-active' : ''}`}
                data-testid="preset-viewer"
                onClick={() => handleSelectPreset('token-viewer-motorcorp')}
              >
                MotorCorp Viewer
              </button>
              <button
                type="button"
                className={`preset-pill-btn ${activeSessionToken === 'token-admin-foreign' ? 'is-active' : ''}`}
                data-testid="preset-foreign"
                onClick={() => handleSelectPreset('token-admin-foreign')}
              >
                ForeignCorp Admin
              </button>
              <button
                type="button"
                className={`preset-pill-btn ${activeSessionToken === 'token-admin-empty' ? 'is-active' : ''}`}
                data-testid="preset-empty"
                onClick={() => handleSelectPreset('token-admin-empty')}
              >
                EmptyCorp Admin
              </button>
              <button
                type="button"
                className={`preset-pill-btn preset-pill-btn--danger ${activeSessionToken === 'invalid-token-xyz' ? 'is-active' : ''}`}
                data-testid="preset-invalid"
                onClick={() => handleSelectPreset('invalid-token-xyz')}
              >
                Invalid Token
              </button>
            </div>
          </section>
        )}

        <main className={activeView === 'overview' ? 'overview-view' : 'workflow-view'}>
          {activeView === 'overview' && (
            <FactoryOverview
              sessionToken={activeSessionToken}
              onActiveTwinChange={handleActiveTwinChange}
              onOpenInvestigations={handleJumpToInvestigations}
              onOpenAssistant={handleJumpToAssistant}
            />
          )}

          {activeView === 'manuals' && (
            <ManualsPage
              sessionToken={activeSessionToken}
              preselectedMachineId={selectedInvestigationMachineId || ''}
            />
          )}
          {activeView === 'guide' && <PresenterGuide onNavigate={setActiveView} />}
          {activeView === 'simulation' && (
            <SimulationDemo
              sessionToken={activeSessionToken}
              selectedMachineId={selectedInvestigationMachineId || ''}
              onSelectMachine={handleActiveTwinChange}
              onOpenInvestigations={(jobId, machineId) => {
                handleJumpToInvestigations(machineId || selectedInvestigationMachineId, jobId);
              }}
              onOpenManuals={() => setActiveView('manuals')}
              onOpenSharing={() => setActiveView('exchange')}
            />
          )}

          {activeView === 'investigations' && (
            <div className="investigations-view-wrap" data-testid="investigations-view">
              <div className="inv-asset-bar">
                <div>
                  <h2 className="inv-asset-title">Investigation desk</h2>
                  <p className="inv-asset-sub">
                    Select a machine to open its case file.
                  </p>
                </div>
                {authorizedMachines.length > 0 && (
                  <div className="inv-machine-pills" role="group" aria-label="Select connected twin">
                    {authorizedMachines.map((m) => (
                      <button
                        key={m.machine_id}
                        type="button"
                        className={`inv-machine-btn ${selectedInvestigationMachineId === m.machine_id ? 'is-active' : ''}`}
                        data-testid={`inv-machine-btn-${m.machine_id}`}
                        onClick={() => setSelectedInvestigationMachineId(m.machine_id)}
                      >
                        {m.display_name}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {selectedInvestigationMachineId ? (
                <InvestigationReview
                  machineId={selectedInvestigationMachineId}
                  sessionToken={activeSessionToken}
                  initialJobId={targetInvestigationJobId}
                  onReviewSubmitted={() => setExchangeRefreshSignal((n) => n + 1)}
                  onOpenReport={(jobId) => handleJumpToReports(jobId, selectedInvestigationMachineId)}
                  onOpenKnowledgeSharing={(target) => {
                    setTargetShareCase(target?.caseId ? target : null);
                    setActiveView('exchange');
                  }}
                />
              ) : (
                <div className="inv-empty-panel" data-testid="inv-no-machine">
                  No machines are available for this account.
                </div>
              )}
            </div>
          )}

          {activeView === 'assistant' && (
            <AssistantPage
              sessionToken={activeSessionToken}
              selectedMachineId={selectedInvestigationMachineId || ''}
              selectedJobId={targetInvestigationJobId}
              machines={authorizedMachines}
              onSelectMachine={handleActiveTwinChange}
            />
          )}

          {activeView === 'reports' && (
            <ReportsPage
              sessionToken={activeSessionToken}
              selectedMachineId={selectedInvestigationMachineId || ''}
              selectedJobId={targetInvestigationJobId}
              machines={authorizedMachines}
              onSelectMachine={handleActiveTwinChange}
            />
          )}

          {activeView === 'exchange' && (
            <div data-testid="knowledge-exchange-view">
              <KnowledgeSharing
                sessionToken={activeSessionToken}
                selectedMachineId={selectedInvestigationMachineId || ''}
                refreshSignal={exchangeRefreshSignal}
                initialCaseId={targetShareCase?.caseId || null}
                initialCaseVersion={targetShareCase?.version || null}
              />
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
