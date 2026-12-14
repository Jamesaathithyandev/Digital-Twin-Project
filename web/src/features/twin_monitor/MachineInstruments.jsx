import React from 'react';

const units = {rpm: 'RPM', temperature: '°C', current: 'A', vibration: 'm/s²', pressure: 'bar'};

function reading(channels, key) {
  const sample = channels[key];
  const unit = sample?.unit || units[key];
  const value = Number.isFinite(sample?.value) ? sample.value : null;
  return {
    text: value === null ? 'Unavailable' : String(value) + ' ' + unit,
    age: value === null ? 'Missing · Awaiting' : sample.freshness === 'fresh' ? 'Fresh' : sample.freshness === 'stale' ? 'Stale reading' : 'Last recorded',
    source: sample?.source_provenance || sample?.provenance,
    time: sample?.observed_at,
  };
}

function ReadingMeta({point, channel}) {
  return <div className="instrument-meta" title={point.time || undefined}>
    <span data-testid={'freshness-'+channel}>{point.age}</span>
    {point.source && <span>{point.source === 'physical' ? 'Measured' : 'Simulated'}</span>}
  </div>;
}

export function MachineInstruments({channels, onRefresh, loading}) {
  const speed = reading(channels, 'rpm');
  const heat = reading(channels, 'temperature');
  const subKeys = channels?.pressure ? ['current', 'vibration', 'pressure'] : ['current', 'vibration'];
  return <div className="instruments" aria-label="Machine readings" data-testid="twin-channels-grid">
    <section className="instrument-card drive-card">
      <header><h3>Drive readings</h3><button type="button" className="refresh-instrument" title="Refresh readings" aria-label="Refresh readings" disabled={loading} onClick={onRefresh}>↻</button></header>
      <div className="speed-display"><span className="speed-wheel" aria-hidden="true">✳</span><strong data-testid="value-rpm">{speed.text}</strong></div>
      <ReadingMeta point={speed} channel="rpm"/>
      <dl>{subKeys.map(key => <div key={key}><dt>{key === 'current' ? 'Current' : key === 'pressure' ? 'Pressure' : 'Vibration'}</dt><dd data-testid={'value-'+key} title={reading(channels,key).age}>{reading(channels,key).text}</dd></div>)}</dl>
    </section>
    <section className="instrument-card temperature-card">
      <header><h3>Motor temperature</h3></header>
      <div className="temperature-dial"><span data-testid="value-temperature">{heat.text}</span></div>
      <ReadingMeta point={heat} channel="temperature"/>
    </section>
  </div>;
}
