import React, { useState, useEffect, useRef } from 'react';
import './MachineRegistry.css';

/**
 * Machine Registry component.
 *
 * CDT Stage 03 · Checkpoint 03L (Document 006 FR-01 & Document 032 Stage 03):
 * - Loads GET /v1/machines using the current in-memory session.
 * - Displays machine names and IDs in stable order.
 * - Selecting a machine notifies the caller via onSelectMachine(machineId).
 * - Shows loading, empty, and generic access-denied states.
 * - Immediately clears previous list and selected twin when session changes.
 * - Ignores responses from superseded requests.
 */
export function MachineRegistry({
  sessionToken,
  selectedMachineId,
  onSelectMachine,
  apiBaseUrl = '',
  onMachinesLoaded,
  onError,
}) {
  const [loadedRecord, setLoadedRecord] = useState({
    sessionToken: null,
    machines: null,
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [refreshNonce, setRefreshNonce] = useState(0);

  // Request generation counter to cancel/ignore superseded requests
  const activeRequestIdRef = useRef(0);

  const cleanSessionToken = (sessionToken || '').trim();

  // Associate loaded machine list with the session selection that produced it.
  // Render those machines ONLY when session matches the current one,
  // including the very first committed render after a switch.
  const isSessionMatch =
    loadedRecord.machines !== null &&
    loadedRecord.sessionToken === cleanSessionToken;

  const machines = isSessionMatch ? loadedRecord.machines : null;

  useEffect(() => {
    const currentRequestId = ++activeRequestIdRef.current;
    const ControllerClass =
      (typeof globalThis !== 'undefined' && globalThis.AbortController) || AbortController;
    const controller = new ControllerClass();

    // Immediately clear previous list when session changes
    setLoadedRecord({ sessionToken: null, machines: null });
    setError(null);

    if (!cleanSessionToken) {
      setLoading(false);
      setError('Session token required');
      return () => {
        controller.abort();
      };
    }

    setLoading(true);

    const executeFetch = async () => {
      try {
        const url = `${apiBaseUrl}/v1/machines`;
        const headers = {
          Accept: 'application/json',
          Authorization: cleanSessionToken.toLowerCase().startsWith('bearer ')
            ? cleanSessionToken
            : `Bearer ${cleanSessionToken}`,
        };

        let response;
        try {
          response = await fetch(url, {
            method: 'GET',
            headers,
            signal: controller.signal,
          });
        } catch (fetchErr) {
          if (fetchErr instanceof TypeError && String(fetchErr).includes('AbortSignal')) {
            response = await fetch(url, {
              method: 'GET',
              headers,
            });
          } else {
            throw fetchErr;
          }
        }

        // Ignore superseded request
        if (activeRequestIdRef.current !== currentRequestId) {
          return;
        }

        if (!response.ok) {
          setLoadedRecord({ sessionToken: null, machines: null });
          let errorMsg = 'Access denied';
          try {
            const errData = await response.json();
            if (errData && errData.error) {
              errorMsg = errData.error;
            }
          } catch {
            // Keep generic error
          }

          if (activeRequestIdRef.current === currentRequestId) {
            setError(errorMsg);
            setLoading(false);
            if (onError) onError(errorMsg);
          }
          return;
        }

        const data = await response.json();

        if (activeRequestIdRef.current !== currentRequestId) {
          return;
        }

        const machineList = Array.isArray(data.machines)
          ? data.machines
          : Array.isArray(data)
          ? data
          : [];

        setLoadedRecord({
          sessionToken: cleanSessionToken,
          machines: machineList,
        });
        setError(null);
        setLoading(false);
        if (onMachinesLoaded) onMachinesLoaded(machineList);
      } catch (err) {
        if (activeRequestIdRef.current !== currentRequestId) {
          return;
        }
        if (err && err.name === 'AbortError') {
          return;
        }

        setLoadedRecord({ sessionToken: null, machines: null });
        const networkErrMsg = 'Access denied';
        setError(networkErrMsg);
        setLoading(false);
        if (onError) onError(networkErrMsg);
      }
    };

    executeFetch();

    return () => {
      controller.abort();
    };
  }, [cleanSessionToken, apiBaseUrl, refreshNonce, onMachinesLoaded, onError]);

  const handleRefresh = () => {
    setRefreshNonce((prev) => prev + 1);
  };

  return (
    <nav className="machine-registry" aria-label="Machine Asset Registry">
      <header className="registry-header">
        <div className="registry-title-row">
          <h2 className="registry-title">Organization Motors</h2>
          <button
            type="button"
            className="btn-refresh-registry"
            onClick={handleRefresh}
            disabled={loading}
            aria-label="Refresh machines list"
          >
            {loading ? 'Refreshing...' : '↻ Refresh'}
          </button>
        </div>
      </header>

      {loading && (
        <div className="registry-status registry-status-loading" role="status" aria-busy="true">
          <span className="registry-spinner" aria-hidden="true"></span>
          <span>Loading authorized machines...</span>
        </div>
      )}

      {error && !loading && (
        <div className="registry-status registry-status-error" role="alert" data-testid="registry-error">
          <span className="error-icon" aria-hidden="true">⚠️</span>
          <span className="error-message">{error}</span>
        </div>
      )}

      {!error && !loading && machines && machines.length === 0 && (
        <div className="registry-status registry-status-empty" role="status" data-testid="registry-empty">
          <span className="empty-icon" aria-hidden="true">📋</span>
          <span>No machines registered for this organization.</span>
        </div>
      )}

      {!error && machines && machines.length > 0 && (
        <ul className="machine-list" role="list" data-testid="machine-list">
          {machines.map((m) => {
            const isSelected = m.machine_id === selectedMachineId;
            return (
              <li key={m.machine_id} className="machine-list-item">
                <button
                  type="button"
                  className={`machine-card-btn ${isSelected ? 'machine-card-btn--selected' : ''}`}
                  onClick={() => onSelectMachine && onSelectMachine(m.machine_id)}
                  aria-pressed={isSelected}
                  data-testid={`machine-card-${m.machine_id}`}
                >
                  <div className="machine-card-header">
                    <span className="machine-icon" aria-hidden="true">⚙️</span>
                    <strong className="machine-name" data-testid={`machine-name-${m.machine_id}`}>
                      {m.display_name}
                    </strong>
                  </div>
                  <div className="machine-card-meta">
                    <span className="machine-id-label">Asset ID:</span>{' '}
                    <code className="machine-id-tag" data-testid={`machine-id-${m.machine_id}`}>
                      {m.machine_id}
                    </code>
                  </div>
                  {isSelected && (
                    <span className="machine-selected-badge" aria-hidden="true">
                      ● Active Twin
                    </span>
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </nav>
  );
}

export default MachineRegistry;
