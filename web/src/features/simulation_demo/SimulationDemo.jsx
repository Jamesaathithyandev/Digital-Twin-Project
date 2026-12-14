import React, { useEffect, useMemo, useRef, useState } from 'react';
import rawData from './scenarioReadings.json';
import { RoleWorkbench } from './RoleWorkbench';
import './SimulationDemo.css';

const SIGNALS = [
  ['rpm', 'Speed', 'RPM', 1500, 1950],
  ['temperature', 'Temperature', '°C', 60, 92],
  ['vibration', 'Vibration', 'm/s²', 1.5, 8],
  ['current', 'Current', 'A', 8, 52],
  ['pressure', 'Pressure', 'bar', 4.0, 8.0],
];

const DEFAULT_SCENARIOS = [
  { id: 'normal', label: 'Healthy operation', fault_code: 'HEALTHY', supported: true, unavailable_reason: null, summary: 'Nominal operating behavior across all connected channels.' },
  { id: 'heat', label: 'Overheating fault', fault_code: 'FLT-001', supported: true, unavailable_reason: null, summary: 'Housing thermal rise while speed, vibration, and supply current remain nominal.' },
  { id: 'load', label: 'Mechanical overload', fault_code: 'FLT-002', supported: true, unavailable_reason: null, summary: 'Elevated supply current with secondary thermal rise and mild speed droop.' },
  { id: 'imbalance', label: 'Rotor imbalance', fault_code: 'FLT-003', supported: true, unavailable_reason: null, summary: 'Steady-speed aggregate RMS vibration rise without spectral decomposition.' },
  { id: 'bearing', label: 'Bearing degradation', fault_code: 'FLT-004', supported: true, unavailable_reason: null, summary: 'Progressive aggregate RMS vibration elevation overlapping imbalance in RMS-only monitoring.' },
  { id: 'dropout', label: 'Sensor dropout', fault_code: 'FLT-005', supported: true, unavailable_reason: null, summary: 'Intermittent 5-second temperature gap leaving 5/10 samples in the final window.' },
  { id: 'stall', label: 'Motor stall', fault_code: 'FLT-006', supported: true, unavailable_reason: null, summary: 'Rotor lock dropping speed to 0 RPM while supply current spikes sharply.' },
  { id: 'pressure_drop', label: 'Discharge pressure drop / seal leak', fault_code: 'FLT-007', supported: false, unavailable_reason: 'Requires pressure and rpm telemetry', summary: 'Manifold discharge pressure drops below 6.0 bar under nominal rotational speed.' },
];

function groupByTime(readings) {
  const map = new Map();
  readings.forEach((r) => {
    const key = r.observed_at;
    if (!map.has(key)) map.set(key, { at: key, values: {} });
    map.get(key).values[r.channel.toLowerCase()] = r.value;
  });
  return Array.from(map.values()).sort((a, b) => a.at.localeCompare(b.at));
}

function pointsFor(frames, step, key, min, max) {
  return frames
    .slice(0, step + 1)
    .map((f, idx) => {
      const value = f.values[key];
      if (value == null) return null;
      const x = (idx / Math.max(1, frames.length - 1)) * 100;
      const clamped = Math.min(1, Math.max(0, (value - min) / (max - min)));
      return `${x.toFixed(1)},${(30 - clamped * 26).toFixed(1)}`;
    })
    .filter(Boolean)
    .join(' ');
}

function buildAuthHeaders(sessionToken, includeJson = false) {
  const headers = { Accept: 'application/json' };
  if (includeJson) headers['Content-Type'] = 'application/json';
  const clean = (sessionToken || '').trim();
  if (clean) {
    headers['Authorization'] = clean.toLowerCase().startsWith('bearer ') ? clean : `Bearer ${clean}`;
  }
  return headers;
}

export function SimulationDemo({
  apiBaseUrl = '',
  sessionToken = 'token-admin-motorcorp',
  selectedMachineId = '',
  onSelectMachine,
  onOpenInvestigations,
  onOpenManuals,
  onOpenSharing,
}) {
  const [machineCatalog, setMachineCatalog] = useState([]);
  const [activeMachineId, setActiveMachineId] = useState(selectedMachineId || 'machine-lathe-01');
  const [scenarios, setScenarios] = useState(DEFAULT_SCENARIOS);
  const [machineMeta, setMachineMeta] = useState(null);
  const [scenarioId, setScenarioId] = useState('heat');
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);

  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState(null);
  const [analysis, setAnalysis] = useState(null);
  const [lastIdempotencyKey, setLastIdempotencyKey] = useState(null);
  const runRequestRef = useRef(0);
  const runAbortRef = useRef(null);

  const invalidateActiveRun = () => {
    runRequestRef.current += 1;
    if (runAbortRef.current) {
      try {
        runAbortRef.current.abort();
      } catch {
        // Ignore abort errors
      }
      runAbortRef.current = null;
    }
    setRunning(false);
    setAnalysis(null);
    setRunError(null);
    setLastIdempotencyKey(null);
    setPlaying(false);
    setStep(0);
  };

  useEffect(() => () => {
    if (runAbortRef.current) {
      try {
        runAbortRef.current.abort();
      } catch {
        // Ignore abort errors
      }
    }
  }, []);

  // Sync incoming selection from Factory Overview cleanly
  useEffect(() => {
    if (selectedMachineId) {
      setActiveMachineId(selectedMachineId);
    }
  }, [selectedMachineId]);

  // Clear stale run state when switching account session
  useEffect(() => {
    invalidateActiveRun();
    if (!(sessionToken || '').trim()) {
      setMachineCatalog([]);
      return;
    }
    let active = true;
    const loadCatalog = async () => {
      try {
        const res = await fetch(`${apiBaseUrl}/v1/factories`, {
          headers: buildAuthHeaders(sessionToken),
        });
        if (!res.ok) return;
        const json = await res.json();
        const facList = Array.isArray(json.factories) ? json.factories : [];
        const rows = [];
        const seen = new Set();
        await Promise.all(
          facList.map(async (fac) => {
            const fRes = await fetch(
              `${apiBaseUrl}/v1/factories/${encodeURIComponent(fac.factory_id)}`,
              { headers: buildAuthHeaders(sessionToken) }
            );
            if (!fRes.ok) return;
            const fJson = await fRes.json();
            (fJson.equipment || []).forEach((eq) => {
              if (eq.twin_machine_id && !seen.has(eq.twin_machine_id)) {
                seen.add(eq.twin_machine_id);
                rows.push({
                  machine_id: eq.twin_machine_id,
                  display_name: eq.display_name,
                  factory_id: fac.factory_id,
                  factory_name: fac.display_name,
                  equipment_type: eq.equipment_type,
                });
              }
            });
          })
        );
        if (!active || rows.length === 0) return;
        setMachineCatalog(rows);
        setActiveMachineId((prev) =>
          prev && rows.some((r) => r.machine_id === prev) ? prev : rows[0].machine_id
        );
      } catch {
        // Standalone test fallback when fetch isn't mocked
      }
    };
    loadCatalog();
    return () => {
      active = false;
    };
  }, [apiBaseUrl, sessionToken]);

  // Fetch asset-supported scenarios whenever machine or session changes
  useEffect(() => {
    if (!(sessionToken || '').trim() || !activeMachineId) return;
    let active = true;
    invalidateActiveRun();

    const loadScenarios = async () => {
      try {
        const res = await fetch(
          `${apiBaseUrl}/v1/machines/${encodeURIComponent(activeMachineId)}/scenarios`,
          { headers: buildAuthHeaders(sessionToken) }
        );
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          if (active && res.status === 404) {
            setMachineMeta(null);
            setRunError(err.error || 'Selected machine is not accessible for this account.');
          }
          return;
        }
        const json = await res.json();
        if (!active) return;
        setMachineMeta(json);
        if (Array.isArray(json.scenarios) && json.scenarios.length > 0) {
          setScenarios(json.scenarios);
          setScenarioId((prev) => {
            const match = json.scenarios.find((s) => s.id === prev);
            if (match?.supported) return prev;
            const firstSupported = json.scenarios.find((s) => s.supported);
            return firstSupported ? firstSupported.id : prev;
          });
        }
      } catch {
        // Standalone unit test fallback
      }
    };
    loadScenarios();
    return () => {
      active = false;
    };
  }, [apiBaseUrl, sessionToken, activeMachineId]);

  const currentScenarioObj = useMemo(
    () => scenarios.find((s) => s.id === scenarioId) || scenarios[0],
    [scenarios, scenarioId]
  );

  const activeAnalysis = useMemo(() => {
    if (!analysis) return null;
    if (analysis.machine?.machine_id && analysis.machine.machine_id !== activeMachineId) {
      return null;
    }
    if (analysis.scenario?.id && analysis.scenario.id !== scenarioId) {
      return null;
    }
    return analysis;
  }, [analysis, activeMachineId, scenarioId]);

  // Use REAL simulation run readings once executed; fall back to preview waveform beforehand
  const frames = useMemo(() => {
    if (activeAnalysis && Array.isArray(activeAnalysis.readings) && activeAnalysis.readings.length > 0) {
      return groupByTime(activeAnalysis.readings);
    }
    const previewRows = rawData[scenarioId] || rawData.heat || [];
    return previewRows.map((row, idx) => ({
      at: String(idx),
      values: {
        rpm: row[0],
        temperature: row[1],
        vibration: row[2],
        current: row[3],
      },
    }));
  }, [activeAnalysis, scenarioId]);

  const frame = frames[Math.min(step, Math.max(0, frames.length - 1))] || { at: '', values: {} };

  useEffect(() => {
    if (!playing || frames.length <= 1) return undefined;
    const timer = setInterval(() => {
      setStep((s) => {
        if (s + 1 >= frames.length) {
          setPlaying(false);
          return s;
        }
        return s + 1;
      });
    }, 350);
    return () => clearInterval(timer);
  }, [playing, frames.length]);

  const executeSimulation = async ({ retryKey = null, retryFailed = false } = {}) => {
    setRunError(null);
    setPlaying(false);
    if (!currentScenarioObj?.supported) {
      setRunError(currentScenarioObj?.unavailable_reason || 'Scenario unavailable on this machine.');
      return;
    }
    const reqId = ++runRequestRef.current;
    const targetMachine = activeMachineId;
    const targetScenario = scenarioId;
    if (runAbortRef.current) {
      try {
        runAbortRef.current.abort();
      } catch {
        // Ignore abort errors
      }
    }
    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    runAbortRef.current = controller;

    const idemKey =
      retryKey ||
      `ui-${targetMachine}-${targetScenario}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
    setLastIdempotencyKey(idemKey);
    setRunning(true);
    try {
      const fetchInit = {
        method: 'POST',
        headers: buildAuthHeaders(sessionToken, true),
        body: JSON.stringify({
          scenario: targetScenario,
          idempotency_key: idemKey,
          retry_failed: retryFailed,
        }),
      };
      if (controller) {
        fetchInit.signal = controller.signal;
      }
      const res = await fetch(
        `${apiBaseUrl}/v1/machines/${encodeURIComponent(targetMachine)}/simulations`,
        fetchInit
      );
      if (runRequestRef.current !== reqId) return;
      const data = await res.json().catch(() => ({}));
      if (runRequestRef.current !== reqId) return;
      if (!res.ok) {
        setRunError(data.error || 'Simulation failed authorization or machine validation.');
        return;
      }
      setAnalysis(data);
      const realFrames = groupByTime(data.readings || []);
      setStep(Math.max(0, realFrames.length - 1));
    } catch (err) {
      if (err?.name === 'AbortError' || runRequestRef.current !== reqId) return;
      setRunError('Could not reach backend simulation endpoint. Check server status and retry.');
    } finally {
      if (runRequestRef.current === reqId) {
        runAbortRef.current = null;
        setRunning(false);
      }
    }
  };

  const permittedSet = useMemo(() => {
    const chans = activeAnalysis?.machine?.permitted_channels || machineMeta?.permitted_channels;
    return chans ? new Set(chans.map((c) => c.toLowerCase())) : null;
  }, [activeAnalysis, machineMeta]);

  const unavailableScenarios = scenarios.filter((s) => !s.supported);

  return (
    <section className="demo-workspace" data-testid="simulation-demo">
      <header className="demo-header">
        <div>
          <h2>Fault simulation</h2>
          <p>
            Run an isolated fault or healthy scenario against the selected machine&apos;s authorized services, approved
            scoped manual library, and local Qwen diagnostic model.
          </p>
        </div>
        <img className="bench-motor" src="/assets/bench-motor.png" alt="Induction motor bench reference" />
      </header>

      {/* Asset & Scenario Context Bar */}
      <div
        className="demo-playback"
        style={{ display: 'grid', gap: 10 }}
        data-testid="sim-asset-selector-bar"
      >
        <div className="demo-control-row" style={{ marginBottom: 0 }}>
          <label htmlFor="sim-machine-select">Target asset</label>
          {machineCatalog.length > 0 ? (
            <select
              id="sim-machine-select"
              data-testid="sim-machine-select"
              value={activeMachineId}
              onChange={(e) => {
                const next = e.target.value;
                invalidateActiveRun();
                setActiveMachineId(next);
                onSelectMachine?.(next);
              }}
            >
              {machineCatalog.map((m) => (
                <option key={m.machine_id} value={m.machine_id}>
                  {m.display_name} — {m.factory_name}
                </option>
              ))}
            </select>
          ) : (
            <strong data-testid="sim-machine-fallback">{activeMachineId}</strong>
          )}

          <label htmlFor="sim-scenario-select">Scenario</label>
          <select
            id="sim-scenario-select"
            data-testid="sim-scenario-select"
            value={scenarioId}
            onChange={(e) => {
              invalidateActiveRun();
              setScenarioId(e.target.value);
            }}
          >
            {scenarios.map((s) => (
              <option key={s.id} value={s.id} disabled={!s.supported}>
                {s.label} ({s.fault_code}){!s.supported ? ' — Unavailable' : ''}
              </option>
            ))}
          </select>

          <button
            type="button"
            className="demo-play"
            onClick={() => executeSimulation()}
            disabled={running || !currentScenarioObj?.supported}
            data-testid="btn-run-simulation"
          >
            {running ? 'Running simulation…' : 'Run fault scenario'}
          </button>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, fontSize: 12.5, color: 'var(--quiet)' }}>
          {machineMeta && (
            <>
              <span>
                Source: <code>{machineMeta.source_id || 'none'}</code>
              </span>
              <span>
                Permitted channels: <strong>{(machineMeta.permitted_channels || []).join(', ')}</strong>
              </span>
            </>
          )}
          {unavailableScenarios.length > 0 && (
            <span style={{ color: '#fcd34d' }} data-testid="sim-unavailable-scenarios-note">
              Unavailable on this asset: {unavailableScenarios.map((u) => u.label).join(', ')} —{' '}
              {unavailableScenarios[0].unavailable_reason}
            </span>
          )}
        </div>

        {runError && (
          <div className="workbench-error" role="alert" data-testid="sim-run-error">
            {runError}
          </div>
        )}
      </div>

      {/* Synchronized Timeline & Channel Charts */}
      <div className="demo-grid">
        <div className="demo-playback">
          <div className="demo-control-row">
            <button
              type="button"
              onClick={() => {
                if (step >= frames.length - 1) setStep(0);
                setPlaying((p) => !p);
              }}
              data-testid="btn-playback-toggle"
            >
              {playing ? 'Pause playback' : 'Play stream'}
            </button>
            <span className="demo-step" data-testid="sim-step-counter">
              Second {step + 1} / {Math.max(1, frames.length)}{' '}
              {activeAnalysis
                ? `· Isolated run ${activeAnalysis.run_id}`
                : '· Preview waveform (run to generate live DB readings)'}
            </span>
          </div>

          <input
            aria-label="Timeline"
            className="demo-scrubber"
            type="range"
            min="0"
            max={Math.max(0, frames.length - 1)}
            value={Math.min(step, Math.max(0, frames.length - 1))}
            onChange={(e) => {
              setPlaying(false);
              setStep(Number(e.target.value));
            }}
          />

          <div className="demo-signals">
            {SIGNALS.map(([key, label, unit, min, max], idx) => {
              const supported = permittedSet ? permittedSet.has(key) : true;
              const val = frame.values?.[key];
              const points = supported ? pointsFor(frames, step, key, min, max) : '';
              return (
                <div key={key} className="demo-measurement" data-testid={`demo-reading-${idx}`}>
                  <span>{label}</span>
                  <p data-testid={`sim-signal-${key}`}>
                    {!supported ? (
                      <span>Not connected</span>
                    ) : val == null ? (
                      'No reading'
                    ) : (
                      `${val} ${unit}`
                    )}
                  </p>
                  {supported && (
                    <svg className="demo-trend" viewBox="0 0 100 32" aria-hidden="true">
                      {points && (
                        <>
                          <polyline fill="none" strokeWidth="2" points={points} />
                          <circle
                            cx={points.split(' ').at(-1).split(',')[0]}
                            cy={points.split(' ').at(-1).split(',')[1]}
                            r="2.4"
                          />
                        </>
                      )}
                    </svg>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        <aside className="demo-explanation" data-testid="sim-scenario-summary">
          <h3>{currentScenarioObj?.label || scenarioId}</h3>
          <p>{currentScenarioObj?.summary}</p>
          <p className="demo-rule" data-testid="demo-temperature-rule">
            {frame.values?.temperature == null
              ? 'No temperature reading at this step: The check cannot run.'
              : frame.values.temperature > 75
                ? `Alert: ${frame.values.temperature} °C is above 75 °C.`
                : `No alert: ${frame.values.temperature} °C is within 75 °C.`}
          </p>
          {frames.length > 1 && (
            <div className="demo-what-changed" data-testid="sim-what-changed" style={{ marginTop: 8, fontSize: 12.5, color: 'var(--quiet)' }}>
              <strong>What changed vs start:</strong>{' '}
              {SIGNALS.filter(([k]) => !permittedSet || permittedSet.has(k))
                .map(([key, label, unit]) => {
                  const startVal = frames[0]?.values?.[key];
                  const curVal = frame.values?.[key];
                  if (startVal == null || curVal == null) return `${label}: —`;
                  const delta = Number((curVal - startVal).toFixed(2));
                  const sign = delta > 0 ? `+${delta}` : `${delta}`;
                  return `${label} ${sign} ${unit}`;
                })
                .join(' · ')}
            </div>
          )}
          <p className="ir-meta-note" style={{ marginTop: 8, fontSize: 12 }}>
            Simulated readings stay isolated inside <code>{activeAnalysis ? activeAnalysis.run_scope : 'sim-<run_id>'}</code> and never overwrite live twin telemetry.
          </p>
          {activeAnalysis?.job_id && onOpenInvestigations && (
            <button
              type="button"
              className="demo-play"
              style={{ marginTop: 12, width: '100%' }}
              onClick={() =>
                onOpenInvestigations(activeAnalysis.job_id, activeAnalysis.machine?.machine_id || activeMachineId)
              }
              data-testid="btn-summary-open-investigation"
            >
              Open this investigation ({activeAnalysis.job_id})
            </button>
          )}
        </aside>
      </div>

      {/* Inspectable 5-Role Workbench */}
      <RoleWorkbench
        analysis={activeAnalysis}
        running={running}
        machine={machineCatalog.find((m) => m.machine_id === activeMachineId)}
        scenarioLabel={currentScenarioObj?.label}
        apiBaseUrl={apiBaseUrl}
        sessionToken={sessionToken}
        onRun={() => executeSimulation()}
        onRetryOfflineModel={() =>
          executeSimulation({ retryKey: lastIdempotencyKey, retryFailed: true })
        }
        onOpenInvestigations={onOpenInvestigations}
        onOpenManuals={onOpenManuals}
        onOpenSharing={onOpenSharing}
      />
    </section>
  );
}
