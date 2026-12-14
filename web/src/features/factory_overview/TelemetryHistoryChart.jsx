import React, { useEffect, useMemo, useRef, useState } from 'react';
import './TelemetryHistoryChart.css';

const CHANNEL_LABELS = {
  rpm: { label: 'Speed', unit: 'RPM' },
  temperature: { label: 'Temperature', unit: '°C' },
  vibration: { label: 'Vibration RMS', unit: 'm/s²' },
  current: { label: 'Supply Current', unit: 'A' },
};

function buildHeaders(sessionToken) {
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

function formatShortTime(isoStr) {
  if (!isoStr) return '—';
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return isoStr;
  return d.toISOString().slice(11, 19) + 'Z';
}

export function TelemetryHistoryChart({ machineId, sessionToken, apiBaseUrl = '' }) {
  const cleanMachineId = (machineId || '').trim();
  const cleanToken = (sessionToken || '').trim();

  const [loaded, setLoaded] = useState({
    machineId: null,
    sessionToken: null,
    data: null,
  });
  const [selectedChannel, setSelectedChannel] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const reqIdRef = useRef(0);

  const isMatch =
    loaded.data !== null &&
    loaded.machineId === cleanMachineId &&
    loaded.sessionToken === cleanToken;

  const history = isMatch ? loaded.data : null;

  useEffect(() => {
    const reqId = ++reqIdRef.current;
    const ControllerClass =
      (typeof globalThis !== 'undefined' && globalThis.AbortController) || AbortController;
    const controller = new ControllerClass();

    setLoaded({ machineId: null, sessionToken: null, data: null });
    setSelectedChannel(null);
    setError(null);

    if (!cleanMachineId || !cleanToken) {
      setLoading(false);
      return () => controller.abort();
    }

    setLoading(true);
    const loadHistory = async () => {
      try {
        const res = await safeFetch(
          `${apiBaseUrl}/v1/machines/${encodeURIComponent(cleanMachineId)}/telemetry/history?limit=40`,
          {
            method: 'GET',
            headers: buildHeaders(cleanToken),
            signal: controller.signal,
          }
        );
        if (reqIdRef.current !== reqId) return;
        if (!res.ok) {
          setError('Telemetry history unavailable or access denied');
          setLoading(false);
          return;
        }
        const json = await res.json();
        if (reqIdRef.current !== reqId) return;
        setLoaded({
          machineId: cleanMachineId,
          sessionToken: cleanToken,
          data: json,
        });
        const supported = Array.isArray(json.supported_channels) ? json.supported_channels : [];
        const firstPopulated =
          supported.find((ch) => (json.channels?.[ch] || []).length > 0) || supported[0] || null;
        setSelectedChannel(firstPopulated);
        setLoading(false);
      } catch (err) {
        if (err && err.name === 'AbortError') return;
        if (reqIdRef.current !== reqId) return;
        setError('Unable to load telemetry history');
        setLoading(false);
      }
    };

    loadHistory();
    return () => {
      controller.abort();
    };
  }, [cleanMachineId, cleanToken, apiBaseUrl]);

  const supportedChannels = history?.supported_channels || [];
  const activeChan =
    selectedChannel && supportedChannels.includes(selectedChannel)
      ? selectedChannel
      : supportedChannels[0] || null;
  const points = activeChan ? history?.channels?.[activeChan] || [] : [];

  const chartGeometry = useMemo(() => {
    if (points.length === 0) return null;
    const width = 420;
    const height = 136;
    const padX = 16;
    const padY = 16;
    const values = points.map((p) => Number(p.value));
    const minVal = Math.min(...values);
    const maxVal = Math.max(...values);
    const span = maxVal - minVal || Math.max(Math.abs(maxVal) * 0.08, 1);

    const coords = points.map((pt, idx) => {
      const x =
        points.length === 1
          ? width / 2
          : padX + (idx / (points.length - 1)) * (width - padX * 2);
      const y = height - padY - ((Number(pt.value) - minVal) / span) * (height - padY * 2);
      return { x, y, pt };
    });

    const linePath = coords
      .map((c, idx) => `${idx === 0 ? 'M' : 'L'}${c.x.toFixed(1)},${c.y.toFixed(1)}`)
      .join(' ');
    const areaPath =
      coords.length >= 2
        ? `${linePath} L${coords[coords.length - 1].x.toFixed(1)},${(height - padY).toFixed(1)} L${coords[0].x.toFixed(1)},${(height - padY).toFixed(1)} Z`
        : '';

    return {
      width,
      height,
      padY,
      coords,
      linePath,
      areaPath,
      minVal,
      maxVal,
      latest: points[points.length - 1],
    };
  }, [points]);

  if (!cleanMachineId) return null;

  return (
    <section className="history-card" data-testid="telemetry-history-section">
      <div className="history-header">
        <div>
          <h4 className="history-title">Past readings</h4>
          <p className="history-sub">
            Live run-scope observations recorded for <code>{cleanMachineId}</code>
          </p>
        </div>

        {supportedChannels.length > 0 && (
          <div className="history-tabs" role="tablist" aria-label="History channel selector">
            {supportedChannels.map((ch) => {
              const meta = CHANNEL_LABELS[ch] || { label: ch.toUpperCase(), unit: '' };
              const active = ch === activeChan;
              return (
                <button
                  key={ch}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  className={`history-tab ${active ? 'is-active' : ''}`}
                  data-testid={`history-tab-${ch}`}
                  onClick={() => setSelectedChannel(ch)}
                >
                  {meta.label}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {loading && (
        <div className="history-state" role="status" data-testid="history-loading">
          Loading past readings…
        </div>
      )}

      {!loading && error && (
        <div className="history-state history-state--error" role="alert" data-testid="history-error">
          {error}
        </div>
      )}

      {!loading && !error && history && points.length === 0 && (
        <div className="history-state" data-testid="history-empty">
          No past readings have been recorded for this measurement.
        </div>
      )}

      {!loading && !error && chartGeometry && (
        <div className="history-chart-wrap" data-testid="history-chart-populated">
          <div className="history-kpis">
            <span className="history-kpi">
              Min: <strong>{chartGeometry.minVal.toFixed(2)} {chartGeometry.latest.unit}</strong>
            </span>
            <span className="history-kpi">
              Max: <strong>{chartGeometry.maxVal.toFixed(2)} {chartGeometry.latest.unit}</strong>
            </span>
            <span className="history-kpi">
              Latest: <strong>{chartGeometry.latest.value} {chartGeometry.latest.unit}</strong>
            </span>
            <span className="history-kpi history-kpi--prov">
              Source: <strong>{chartGeometry.latest.provenance}</strong>
            </span>
          </div>

          <svg
            className="history-svg"
            viewBox={`0 0 ${chartGeometry.width} ${chartGeometry.height}`}
            role="img"
            aria-label={`${activeChan} historical trend chart with ${points.length} samples`}
          >
            <defs>
              <linearGradient id="histAreaTeal" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="rgba(20, 184, 166, 0.34)" />
                <stop offset="100%" stopColor="rgba(20, 184, 166, 0.02)" />
              </linearGradient>
            </defs>
            {[0.25, 0.5, 0.75].map((frac) => {
              const y = chartGeometry.padY + frac * (chartGeometry.height - chartGeometry.padY * 2);
              return (
                <line
                  key={frac}
                  x1="12"
                  y1={y}
                  x2={chartGeometry.width - 12}
                  y2={y}
                  stroke="rgba(148, 163, 184, 0.14)"
                  strokeDasharray="3 3"
                />
              );
            })}
            {chartGeometry.areaPath && (
              <path d={chartGeometry.areaPath} fill="url(#histAreaTeal)" />
            )}
            {chartGeometry.coords.length >= 2 && (
              <path
                d={chartGeometry.linePath}
                fill="none"
                stroke="#2dd4bf"
                strokeWidth="2.2"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            )}
            {chartGeometry.coords.map((c, idx) => (
              <circle
                key={`${c.pt.event_id}-${idx}`}
                cx={c.x}
                cy={c.y}
                r={idx === chartGeometry.coords.length - 1 ? 4 : 2.6}
                fill={idx === chartGeometry.coords.length - 1 ? '#5eead4' : '#14b8a6'}
                stroke="#0c1219"
                strokeWidth="1.2"
              >
                <title>
                  {c.pt.value} {c.pt.unit} at {c.pt.observed_at}
                </title>
              </circle>
            ))}
          </svg>

          <div className="history-axis-times">
            <span>{formatShortTime(points[0]?.observed_at)}</span>
            <span>{points.length} points recorded</span>
            <span>{formatShortTime(points[points.length - 1]?.observed_at)}</span>
          </div>
        </div>
      )}
    </section>
  );
}
