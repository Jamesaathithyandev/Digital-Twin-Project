import React, { useState } from 'react';
import { equipmentName, equipmentPortrait } from '../factory_floor/floorArtwork';

const TONE_TEXT = {
  connected: 'Monitored',
  stale: 'Older readings',
  fault: 'Needs attention',
  awaiting: 'Waiting for readings',
  illustrative: 'Map only',
};

export function EquipmentListPanel({
  equipment = [],
  selectedEquipmentId = null,
  statusByEquipmentId = {},
  loading = false,
  onSelectEquipment,
}) {
  const [expanded, setExpanded] = useState(false);
  return (
    <aside
      className={"equipment-list-panel" + (expanded ? " is-expanded" : "")}
      aria-label="Factory floor equipment list"
      data-testid="equipment-list-panel"
    >
      <div className="panel-head-row">
        <div>
          <h2 className="panel-title">Equipment</h2><span className="panel-count-badge">{equipment.length} machines</span>
        </div>
        {equipment.length > 2 && <button type="button" className="list-expand" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? 'Show less' : 'View all'}</button>}
      </div>

      {loading && (
        <div className="panel-empty" role="status" data-testid="equipment-list-loading">
          Loading equipment…
        </div>
      )}

      {!loading && equipment.length === 0 && (
        <div className="panel-empty" data-testid="equipment-list-empty">
          No equipment is listed for this factory.
        </div>
      )}

      {!loading && equipment.length > 0 && (
        <ul className="equipment-list" role="list">
          {equipment.map((item) => {
            const active = item.equipment_id === selectedEquipmentId;
            const tone =
              statusByEquipmentId[item.equipment_id] ||
              (item.is_illustrative ? 'illustrative' : 'connected');
            const statusText = TONE_TEXT[tone] || 'Monitored';
            const portrait = equipmentPortrait(item);

            return (
              <li key={item.equipment_id} className="equipment-list-item">
                <button
                  type="button"
                  className={`equipment-row-btn ${active ? 'is-selected' : ''} tone-${tone}`}
                  data-testid={`equipment-list-item-${item.equipment_id}`}
                  aria-pressed={active}
                  onClick={() => onSelectEquipment(item.equipment_id)}
                >
                  {portrait && <img className="eq-thumb" src={portrait} alt="" />}
                  <div className="eq-row-top">
                    <span className="eq-row-name">{equipmentName(item)}</span>
                    <span className={`eq-status-chip chip-${tone}`}>{statusText}</span>
                  </div>
                  <span className="row-chevron" aria-hidden="true">›</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </aside>
  );
}
