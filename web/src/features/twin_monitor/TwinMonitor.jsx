import React, { useState, useEffect, useRef } from 'react';
import { MachineInstruments } from './MachineInstruments';
import './TwinMonitor.css';

export const CHANNELS_CONFIG = {
  rpm: {
    key: 'rpm',
    title: 'Rotational Speed',
    defaultUnit: 'RPM',
    icon: '⚙️',
    description: 'Rotor rotational velocity in revolutions per minute',
  },
  temperature: {
    key: 'temperature',
    title: 'Motor Temperature',
    defaultUnit: '°C',
    icon: '🌡️',
    description: 'Motor housing surface temperature in degrees Celsius',
  },
  vibration: {
    key: 'vibration',
    title: 'Vibration RMS',
    defaultUnit: 'm/s²',
    icon: '〰️',
    description: 'Radial single-axis acceleration RMS in m/s²',
  },
  current: {
    key: 'current',
    title: 'Motor Supply Current',
    defaultUnit: 'A',
    icon: '⚡',
    description: 'Motor supply line RMS current in amperes',
  },
  pressure: {
    key: 'pressure',
    title: 'Discharge Pressure',
    defaultUnit: 'bar',
    icon: '🧭',
    description: 'Manifold or line fluid discharge pressure in bar',
  },
};

/**
 * React Digital Twin Monitor feature component.
 *
 * CDT Stage 03 · Checkpoint 03J (Document 007 §5 & Document 032 Stage 03):
 * - Fetches GET /v1/machines/{id}/twin through local test setup.
 * - Displays RPM, temperature, vibration, and current with units, timestamps, freshness, and provenance.
 * - Displays loading, unavailable/awaiting readings, and generic access error.
 * - Keeps numeric zero distinct from unavailable readings.
 * - Keeps runtime session token in memory and sends it only in Authorization header.
 * - Immediately hides readings from prior selection when machine or session changes.
 * - Cancels and ignores superseded requests so only the current request updates display/loading/error.
 * - Clears all previous machine data upon access denial.
 */
export function TwinMonitor({
  machineId,
  sessionToken,
  apiBaseUrl = '',
  onDataLoaded,
  onError,
  compact = false,
  instrumentRail = false,
}) {
  // Associate loaded readings with the machine and session selection that produced them
  const [loadedRecord, setLoadedRecord] = useState({
    machineId: null,
    sessionToken: null,
    data: null,
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [refreshNonce, setRefreshNonce] = useState(0);

  // Request generation counter to cancel/ignore superseded requests
  const activeRequestIdRef = useRef(0);
  const onDataLoadedRef = useRef(onDataLoaded);
  const onErrorRef = useRef(onError);
  onDataLoadedRef.current = onDataLoaded;
  onErrorRef.current = onError;

  const cleanMachineId = (machineId || '').trim();
  const cleanSessionToken = (sessionToken || '').trim();

  // Render readings ONLY when the selection that produced them exactly matches the current one.
  // This guarantees that the very first committed render after changing machine or session
  // contains no previous readings, before any effect or state update runs.
  const isSelectionMatch =
    loadedRecord.data !== null &&
    loadedRecord.machineId === cleanMachineId &&
    loadedRecord.sessionToken === cleanSessionToken;

  const twinState = isSelectionMatch ? loadedRecord.data : null;

  useEffect(() => {
    // Generate a unique ID for this request cycle
    const currentRequestId = ++activeRequestIdRef.current;
    const ControllerClass =
      (typeof globalThis !== 'undefined' && globalThis.AbortController) || AbortController;
    const controller = new ControllerClass();

    // Immediately hide readings from prior selection when selection changes
    setLoadedRecord({ machineId: null, sessionToken: null, data: null });
    setError(null);

    if (!cleanMachineId) {
      setLoading(false);
      setError('Machine identifier required');
      return () => {
        controller.abort();
      };
    }

    setLoading(true);

    const executeFetch = async () => {
      try {
        const url = `${apiBaseUrl}/v1/machines/${encodeURIComponent(cleanMachineId)}/twin`;
        const headers = {
          Accept: 'application/json',
        };

        // Session token is strictly sent in Authorization header
        if (cleanSessionToken) {
          headers['Authorization'] = cleanSessionToken.toLowerCase().startsWith('bearer ')
            ? cleanSessionToken
            : `Bearer ${cleanSessionToken}`;
        }

        let response;
        try {
          response = await fetch(url, {
            method: 'GET',
            headers,
            signal: controller.signal,
          });
        } catch (fetchErr) {
          if (fetchErr instanceof TypeError && String(fetchErr).includes('AbortSignal')) {
            // Fallback for jsdom test runner where jsdom AbortSignal is incompatible with Node's native fetch
            response = await fetch(url, {
              method: 'GET',
              headers,
            });
          } else {
            throw fetchErr;
          }
        }

        // If superseded by a newer request, discard result completely
        if (activeRequestIdRef.current !== currentRequestId) {
          return;
        }

        if (!response.ok) {
          // Enforce security requirement: a denied request displays NO previous machine data
          setLoadedRecord({ machineId: null, sessionToken: null, data: null });
          let errorMsg = 'Machine not found or access denied';
          try {
            const errData = await response.json();
            if (errData && errData.error) {
              errorMsg = errData.error;
            }
          } catch {
            // Keep generic message on JSON parse failure
          }

          if (activeRequestIdRef.current === currentRequestId) {
            setError(errorMsg);
            setLoading(false);
            if (onErrorRef.current) onErrorRef.current(errorMsg);
          }
          return;
        }

        const data = await response.json();

        // Check again after JSON parsing to guard against race conditions
        if (activeRequestIdRef.current !== currentRequestId) {
          return;
        }

        // Associate loaded readings with the exact machine and session selection that produced them
        setLoadedRecord({
          machineId: cleanMachineId,
          sessionToken: cleanSessionToken,
          data,
        });
        setError(null);
        setLoading(false);
        if (onDataLoadedRef.current) onDataLoadedRef.current(data);
      } catch (err) {
        // If this request was superseded or explicitly aborted, ignore it completely
        if (activeRequestIdRef.current !== currentRequestId) {
          return;
        }
        if (err && err.name === 'AbortError') {
          return;
        }

        // On unhandled or network failure, clear data and show generic access error
        setLoadedRecord({ machineId: null, sessionToken: null, data: null });
        const networkErrMsg = 'Machine not found or access denied';
        setError(networkErrMsg);
        setLoading(false);
        if (onErrorRef.current) onErrorRef.current(networkErrMsg);
      }
    };

    executeFetch();

    return () => {
      controller.abort();
    };
  }, [cleanMachineId, cleanSessionToken, apiBaseUrl, refreshNonce]);

  const handleRefresh = () => {
    setRefreshNonce((prev) => prev + 1);
  };

  if (instrumentRail && twinState && !error) {
    return <MachineInstruments channels={twinState.channels || {}} onRefresh={handleRefresh} loading={loading} />;
  }

  return (
    <section className={compact ? "twin-monitor twin-monitor--compact" : "twin-monitor"} aria-label={compact ? "Machine readings" : "Digital Twin Condition Monitor"}>
      <header className="twin-monitor-header">
        <div className="twin-header-title-row">
          <h2 className="twin-header-title">
            {compact ? 'Latest readings' : <>Motor Twin Condition: <span className="twin-machine-id">{machineId || 'None'}</span></>}
          </h2>
          <button
            type="button"
            className="btn-refresh"
            onClick={handleRefresh}
            disabled={loading}
            aria-label="Refresh twin condition"
          >
            {loading ? 'Refreshing...' : '↻ Refresh'}
          </button>
        </div>
      </header>

      {loading && (
        <div className="twin-status-banner twin-status-loading" role="status" aria-busy="true">
          <span className="spinner" aria-hidden="true"></span>
          <span>{compact ? 'Loading readings…' : 'Loading live motor twin telemetry...'}</span>
        </div>
      )}

      {error && !loading && (
        <div className="twin-status-banner twin-status-error" role="alert" data-testid="twin-error">
          <span className="error-icon" aria-hidden="true">⚠️</span>
          <span className="error-message">{error}</span>
        </div>
      )}

      {compact && !error && twinState &&
        Object.values(twinState.channels || {}).some((reading) => reading?.freshness === 'stale') && (
          <p className="reading-freshness-note">Stale readings are the last values recorded. They may have changed since then.</p>
      )}

      {!error && twinState && (
        <div className="twin-channels-grid" data-testid="twin-channels-grid">
          {Object.entries(CHANNELS_CONFIG).map(([key, config]) => {
            const snapshot = twinState.channels ? twinState.channels[key] : null;
            // Distinguish valid numeric 0 from unavailable/null readings:
            // 0 is a valid finite measurement (e.g. 0 RPM motor stationary, 0 A de-energized)
            const hasValue =
              snapshot &&
              snapshot.value !== null &&
              snapshot.value !== undefined &&
              !Number.isNaN(snapshot.value);

            const displayValue = hasValue ? snapshot.value : null;
            const unit = (snapshot && snapshot.unit) || config.defaultUnit;
            const freshness = (snapshot && snapshot.freshness) || 'awaiting_data';
            const observedAt = (snapshot && snapshot.observed_at) || '—';
            const provenance =
              (snapshot && (snapshot.source_provenance || snapshot.provenance)) || (compact ? 'unknown' : 'simulated');

            const freshnessClass =
              freshness === 'fresh'
                ? 'freshness--fresh'
                : freshness === 'stale'
                ? 'freshness--stale'
                : 'freshness--awaiting';

            const freshnessLabel =
              freshness === 'fresh'
                ? 'Fresh'
                : freshness === 'stale'
                ? 'Stale'
                : 'Awaiting Data';

            return (
              <article
                key={key}
                className={`channel-card ${!hasValue ? 'channel-card--unavailable' : ''}`}
                data-testid={`channel-${key}`}
                aria-labelledby={`channel-title-${key}`}
              >
                <header className="channel-card-header">
                  <div className="channel-title-row">
                    <span className="channel-icon" aria-hidden="true">
                      {config.icon}
                    </span>
                    <h3 id={`channel-title-${key}`} className="channel-title">
                      {compact
                        ? {
                            rpm: 'Speed',
                            temperature: 'Temperature',
                            vibration: 'Vibration',
                            current: 'Current',
                            pressure: 'Pressure',
                          }[key]
                        : config.title}
                    </h3>
                  </div>
                  <span
                    className={`freshness-badge ${freshnessClass}`}
                    data-testid={`freshness-${key}`}
                  >
                    {compact && freshness === 'stale' ? 'Stale reading' : freshnessLabel}
                  </span>
                  <span
                    className={`provenance-pill provenance-${hasValue ? (provenance === 'physical' ? 'measured' : 'simulated') : 'missing'}`}
                    data-testid={`signal-origin-${key}`}
                  >
                    {hasValue
                      ? provenance === 'physical'
                        ? 'Measured'
                        : 'Simulated'
                      : 'Missing'}
                  </span>
                </header>

                <div className="channel-card-content">
                  <div className="channel-reading-display">
                    {hasValue ? (
                      <span className="channel-numeric-value" data-testid={`value-${key}`}>
                        {displayValue}
                        <span className="channel-unit-label"> {unit}</span>
                      </span>
                    ) : (
                      <span
                        className="channel-numeric-value channel-numeric-value--unavailable"
                        data-testid={`value-${key}`}
                      >
                        Unavailable
                        <span className="channel-unit-label"> ({unit})</span>
                      </span>
                    )}
                  </div>
                  {!compact && <p className="channel-description">{config.description}</p>}
                </div>

                <footer className="channel-card-footer">
                  {compact ? (
                    <details className="reading-source">
                      <summary>{hasValue ? (provenance === 'simulated' ? 'Simulated' : provenance === 'physical' ? 'Sensor reading' : provenance === 'unknown' ? 'Source unknown' : provenance) : 'Reading details'}</summary>
                      <p>Source: <span data-testid={`provenance-${key}`}>{provenance}</span></p>
                      <p>Recorded: <time dateTime={observedAt !== '—' ? observedAt : undefined} data-testid={`time-${key}`}>{observedAt}</time></p>
                    </details>
                  ) : (
                  <div className="channel-metadata-row">
                    <span className="metadata-item">
                      <strong className="metadata-key">Observed:</strong>{' '}
                      <time
                        dateTime={observedAt !== '—' ? observedAt : undefined}
                        data-testid={`time-${key}`}
                      >
                        {observedAt}
                      </time>
                    </span>
                    <span className="metadata-item">
                      <strong className="metadata-key">Source:</strong>{' '}
                      <span className="provenance-tag" data-testid={`provenance-${key}`}>
                        {provenance}
                      </span>
                    </span>
                  </div>
                  )}
                </footer>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

export default TwinMonitor;
