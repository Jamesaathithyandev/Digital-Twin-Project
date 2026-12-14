import React, { useCallback } from 'react';
import { equipmentPortrait } from '../factory_floor/floorArtwork';
import { TwinMonitor, CHANNELS_CONFIG } from '../twin_monitor/TwinMonitor';
import { TelemetryHistoryChart } from './TelemetryHistoryChart';

const ALL_STANDARD_CHANNELS = ['rpm', 'temperature', 'vibration', 'current', 'pressure'];

const TYPE_LABELS = {
  cnc_lathe: 'CNC Lathe Enclosure',
  motor: 'Industrial Drive Motor',
  robot_cell: 'Robotic Handling Cell',
  conveyor: 'Production Conveyor Line',
  pump: 'Centrifugal Coolant Pump',
  compressor: 'Plant Air Compressor',
};

export function EquipmentDetailPanel({
  equipment = null,
  sessionToken,
  apiBaseUrl = '',
  floorLoading = false,
  onTwinDataLoaded,
  onOpenInvestigations,
  onOpenAssistant,
  onOpenMachine,
}) {
  const isPreview = Boolean(onOpenMachine);
  const equipmentId = equipment?.equipment_id;
  const handleTwinLoaded = useCallback(
    (data) => {
      if (onTwinDataLoaded && equipmentId) {
        onTwinDataLoaded(equipmentId, data);
      }
    },
    [onTwinDataLoaded, equipmentId]
  );

  if (floorLoading) {
    return (
      <section
        className="equipment-detail-panel detail-empty-state"
        aria-label="Selected equipment details"
        data-testid="equipment-detail-loading"
      >
        <p>Loading equipment…</p>
      </section>
    );
  }

  if (!equipment) {
    return (
      <section
        className="equipment-detail-panel detail-empty-state"
        aria-label="Selected equipment details"
        data-testid="equipment-detail-empty"
      >
        <p>Select a machine to see its readings.</p>
      </section>
    );
  }

  const supportedSet = new Set(
    (equipment.supported_channels || []).map((c) => c.toLowerCase())
  );
  const unsupportedChannels =
    !equipment.is_illustrative && supportedSet.size > 0
      ? ALL_STANDARD_CHANNELS.filter((ch) => !supportedSet.has(ch))
      : [];

  return (
    <section
      className="equipment-detail-panel"
      aria-label={`Details for ${equipment.display_name}`}
      data-testid="equipment-detail-panel"
    >
      <div className="detail-header">
        <div>
          <div className="detail-eyebrow-row">
            <span className="detail-type-pill">
              {TYPE_LABELS[equipment.equipment_type] || equipment.equipment_type}
            </span>
            <span
              className={`detail-conn-pill ${
                equipment.is_illustrative ? 'is-illustrative' : 'is-connected'
              }`}
              data-testid="detail-connectivity-badge"
            >
              {equipment.is_illustrative ? 'Map only' : 'Monitored'}
            </span>
          </div>
          <h3 className="detail-asset-name" data-testid="detail-equipment-name">
            {equipment.display_name}
          </h3>
          <p className="detail-location-line" data-testid="detail-equipment-location">
            {equipment.zone_label || equipment.zone_id}
          </p>
        </div>

        {equipmentPortrait(equipment) && <img className="detail-portrait" src={equipmentPortrait(equipment)} alt="" />}
        {onOpenMachine ? (
          <button
            type="button"
            className="detail-jump-btn"
            data-testid="btn-inspect-machine"
            onClick={() => onOpenMachine(equipment.equipment_id)}
          >
            Machine history
          </button>
        ) : !equipment.is_illustrative && equipment.twin_machine_id && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {onOpenInvestigations && (
              <button
                type="button"
                className="detail-jump-btn"
                data-testid="btn-inspect-investigations"
                onClick={() => onOpenInvestigations(equipment.twin_machine_id)}
              >
                Open investigation
              </button>
            )}
            {onOpenAssistant && (
              <button
                type="button"
                className="detail-jump-btn"
                data-testid="btn-ask-assistant"
                onClick={() => onOpenAssistant(equipment.twin_machine_id)}
              >
                Ask about this machine
              </button>
            )}
          </div>
        )}
      </div>
      {isPreview && !equipment.is_illustrative && equipment.twin_machine_id && (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', margin: '0 0 8px' }}>
          {onOpenInvestigations && (
            <button
              type="button"
              className="detail-jump-btn"
              data-testid="btn-preview-open-investigation"
              onClick={() => onOpenInvestigations(equipment.twin_machine_id)}
            >
              Open investigation
            </button>
          )}
          {onOpenAssistant && (
            <button
              type="button"
              className="detail-jump-btn"
              data-testid="btn-preview-ask-machine"
              onClick={() => onOpenAssistant(equipment.twin_machine_id)}
            >
              Ask about this machine
            </button>
          )}
        </div>
      )}

      {equipment.equipment_type === 'cnc_lathe' && !equipment.is_illustrative && equipment.twin_machine_id && (
        <p className="detail-context">These readings are from the lathe’s spindle motor.</p>
      )}

      {equipment.is_illustrative || !equipment.twin_machine_id ? (
        <div className="detail-illustrative-box" data-testid="illustrative-only-notice">
          <h4>No readings for this equipment</h4>
          <p>
            This model shows where the equipment sits on the floor.
          </p>
        </div>
      ) : (
        <div className="detail-twin-stack">
          <TwinMonitor
            machineId={equipment.twin_machine_id}
            sessionToken={sessionToken}
            apiBaseUrl={apiBaseUrl}
            onDataLoaded={handleTwinLoaded}
            compact
            instrumentRail={isPreview}
          />

          {!isPreview && unsupportedChannels.length > 0 && (
            <details className="unsupported-signals-card" data-testid="unsupported-signals-section">
              <summary className="unsupported-title">Measurements this machine does not report</summary>
              <ul className="unsupported-list">
                {unsupportedChannels.map((ch) => {
                  const cfg = CHANNELS_CONFIG[ch] || { title: ch.toUpperCase(), defaultUnit: '' };
                  return (
                    <li
                      key={ch}
                      className="unsupported-item"
                      data-testid={`unsupported-signal-${ch}`}
                    >
                      <span>
                        {cfg.title} ({cfg.defaultUnit || ch})
                      </span>
                      <span className="unsupported-tag">Unavailable — Not Wired</span>
                    </li>
                  );
                })}
              </ul>
            </details>
          )}

          {!isPreview && <details className="equipment-disclosure">
            <summary>Reading history</summary>
            <TelemetryHistoryChart
              machineId={equipment.twin_machine_id}
              sessionToken={sessionToken}
              apiBaseUrl={apiBaseUrl}
            />
          </details>}
        </div>
      )}
      {!isPreview && equipment.twin_machine_id && !equipment.is_illustrative && (
        <details className="equipment-disclosure" data-testid="equipment-technical-details">
          <summary>Technical details</summary>
          <p>Machine ID: <code>{equipment.twin_machine_id}</code></p>
          {equipment.twin_role_note && <p data-testid="detail-role-note">{equipment.twin_role_note}</p>}
        </details>
      )}
    </section>
  );
}
