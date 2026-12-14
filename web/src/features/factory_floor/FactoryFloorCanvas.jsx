import React, { useMemo, useRef, useState } from 'react';
import { EquipmentFloorNode } from './equipmentModels';
import { isoProject, projectPoly, toSvgPoints } from './isoGeometry';
import './FactoryFloorCanvas.css';

const ORIGIN_X = 480;
const ORIGIN_Y = 92;

const ZONE_ACCENTS = {
  machining: 'rgba(20, 184, 166, 0.24)',
  automation: 'rgba(56, 189, 248, 0.20)',
  logistics: 'rgba(148, 163, 184, 0.22)',
  hydraulics: 'rgba(20, 184, 166, 0.26)',
  compression: 'rgba(245, 158, 11, 0.22)',
  distribution: 'rgba(148, 163, 184, 0.22)',
};

export function FactoryFloorCanvas({
  factory,
  equipment = [],
  selectedEquipmentId = null,
  statusByEquipmentId = {},
  onSelectEquipment,
}) {
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef({ active: false, moved: false, startX: 0, startY: 0, origPanX: 0, origPanY: 0 });

  const cols = factory?.floor_columns || 12;
  const rows = factory?.floor_rows || 8;
  const zones = factory?.zones || [];
  const left = isoProject(0, rows, 0, ORIGIN_X, ORIGIN_Y).x - 36;
  const right = isoProject(cols, 0, 0, ORIGIN_X, ORIGIN_Y).x + 36;
  const top = ORIGIN_Y - 81;
  const bottom = isoProject(cols, rows, -0.28, ORIGIN_X, ORIGIN_Y).y + 24;
  const centerX = (left + right) / 2;
  const centerY = (top + bottom) / 2;

  const slabPoints = useMemo(() => {
    const top = projectPoly(
      [
        { x: 0, y: 0, z: 0 },
        { x: cols, y: 0, z: 0 },
        { x: cols, y: rows, z: 0 },
        { x: 0, y: rows, z: 0 },
      ],
      ORIGIN_X,
      ORIGIN_Y
    );
    const leftEdge = projectPoly(
      [
        { x: 0, y: rows, z: 0 },
        { x: cols, y: rows, z: 0 },
        { x: cols, y: rows, z: -0.28 },
        { x: 0, y: rows, z: -0.28 },
      ],
      ORIGIN_X,
      ORIGIN_Y
    );
    const rightEdge = projectPoly(
      [
        { x: cols, y: 0, z: 0 },
        { x: cols, y: rows, z: 0 },
        { x: cols, y: rows, z: -0.28 },
        { x: cols, y: 0, z: -0.28 },
      ],
      ORIGIN_X,
      ORIGIN_Y
    );
    return { top, leftEdge, rightEdge };
  }, [cols, rows]);

  const gridLines = useMemo(() => {
    const lines = [];
    for (let x = 1; x < cols; x += 1) {
      const a = isoProject(x, 0, 0, ORIGIN_X, ORIGIN_Y);
      const b = isoProject(x, rows, 0, ORIGIN_X, ORIGIN_Y);
      lines.push({ key: `gx-${x}`, a, b });
    }
    for (let y = 1; y < rows; y += 1) {
      const a = isoProject(0, y, 0, ORIGIN_X, ORIGIN_Y);
      const b = isoProject(cols, y, 0, ORIGIN_X, ORIGIN_Y);
      lines.push({ key: `gy-${y}`, a, b });
    }
    return lines;
  }, [cols, rows]);

  const sortedEquipment = useMemo(() => {
    return [...equipment].sort((a, b) => a.pos_x + a.pos_y - (b.pos_x + b.pos_y));
  }, [equipment]);

  const handlePointerDown = (event) => {
    if (event.target.closest('.floor-equipment-node')) {
      return;
    }
    dragRef.current = {
      active: true,
      moved: false,
      startX: event.clientX,
      startY: event.clientY,
      origPanX: pan.x,
      origPanY: pan.y,
    };
  };

  const handlePointerMove = (event) => {
    if (!dragRef.current.active) return;
    const dx = event.clientX - dragRef.current.startX;
    const dy = event.clientY - dragRef.current.startY;
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) {
      dragRef.current.moved = true;
      setPan({
        x: Math.max(-220, Math.min(220, dragRef.current.origPanX + dx)),
        y: Math.max(-160, Math.min(160, dragRef.current.origPanY + dy)),
      });
    }
  };

  const handlePointerUp = () => {
    dragRef.current.active = false;
  };

  const handleZoomIn = () => setZoom((z) => Math.min(1.85, Number((z + 0.2).toFixed(2))));
  const handleZoomOut = () => setZoom((z) => Math.max(0.7, Number((z - 0.2).toFixed(2))));
  const handleResetView = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  if (!factory) {
    return (
      <div className="factory-floor-shell factory-floor-empty" data-testid="factory-floor-empty">
        <p>Opening the factory floor…</p>
      </div>
    );
  }

  return (
    <section
      className="factory-floor-shell"
      aria-label={`${factory.display_name} interactive floor layout`}
      data-testid="factory-floor-canvas"
    >
      <div className="floor-hud-top">
        <div className="floor-title-cluster">
          <h2 className="floor-heading">
            {factory.display_name}
          </h2>
          <p className="floor-subtitle">Select equipment on the map.</p>
        </div>

        <div className="floor-controls" role="toolbar" aria-label="Floor camera controls">
          <button
            type="button"
            className="floor-ctrl-btn"
            onClick={handleZoomIn}
            aria-label="Zoom in floor view"
            data-testid="btn-floor-zoom-in"
          >
            +
          </button>
          <button
            type="button"
            className="floor-ctrl-btn"
            onClick={handleZoomOut}
            aria-label="Zoom out floor view"
            data-testid="btn-floor-zoom-out"
          >
            −
          </button>
          <button
            type="button"
            className="floor-ctrl-btn floor-ctrl-reset"
            onClick={handleResetView}
            aria-label="Reset floor view"
            data-testid="btn-floor-reset"
          >
            Reset ({Math.round(zoom * 100)}%)
          </button>
        </div>
      </div>

      <div
        className="floor-viewport"
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerLeave={handlePointerUp}
      >
        <svg
          className="floor-svg"
          viewBox={`${left} ${top} ${right - left} ${bottom - top}`}
          role="group"
          aria-label={`Interactive isometric floor map for ${factory.display_name}`}
        >
          <defs>
            <radialGradient id="floorAmbient" cx="50%" cy="46%" r="55%">
              <stop offset="0%" stopColor="rgba(20, 184, 166, 0.14)" />
              <stop offset="65%" stopColor="rgba(15, 23, 42, 0.04)" />
              <stop offset="100%" stopColor="rgba(9, 13, 18, 0)" />
            </radialGradient>
          </defs>

          <rect x={left} y={top} width={right - left} height={bottom - top} fill="url(#floorAmbient)" />

          <g
            transform={`translate(${centerX + pan.x}, ${centerY + pan.y}) scale(${zoom}) translate(${-centerX}, ${-centerY})`}
          >
            {/* Extruded isometric concrete/slate floor slab */}
            <polygon points={slabPoints.leftEdge} fill="#0e141c" stroke="rgba(148, 163, 184, 0.18)" strokeWidth="1" />
            <polygon points={slabPoints.rightEdge} fill="#0a0f16" stroke="rgba(148, 163, 184, 0.14)" strokeWidth="1" />
            <polygon points={slabPoints.top} fill="#25334b" stroke="#7184a7" strokeWidth="1.2" />

            {/* Subtle architectural floor grid */}
            {gridLines.map((ln) => (
              <line
                key={ln.key}
                x1={ln.a.x}
                y1={ln.a.y}
                x2={ln.b.x}
                y2={ln.b.y}
                stroke="rgba(148, 163, 184, 0.09)"
                strokeWidth="0.9"
              />
            ))}

            {/* Cutaway walls with repeated glazed bays on the two rear edges. */}
            {[
              { length: rows, at: (distance, z) => ({ x: 0, y: distance, z }) },
              { length: cols, at: (distance, z) => ({ x: distance, y: 0, z }) },
            ].map(({ length, at }, index) => {
              const face = (start, end, low, high) => projectPoly(
                [at(start, low), at(end, low), at(end, high), at(start, high)],
                ORIGIN_X, ORIGIN_Y
              );
              return (
                <g key={index} aria-hidden="true">
                  <polygon points={face(0, length, 0, 2)} fill={index === 0 ? '#2c3957' : '#263450'} stroke="#617394" />
                  <polygon points={face(0, length, 1.82, 2)} fill="#51658d" />
                  <polygon points={face(0, length, 0, 0.25)} fill="#151d32" />
                  {Array.from({ length: Math.floor(length) }, (_, bay) => (
                    <g key={bay}>
                      <polygon points={face(bay + 0.12, bay + 0.84, 0.77, 1.55)} fill={bay % 3 === 1 ? '#58729d' : '#182740'} stroke="#6f89b6" strokeWidth="0.65" />
                      <polygon points={face(bay + 0.46, bay + 0.51, 0.77, 1.55)} fill="#a0b1d2" opacity="0.52" />
                    </g>
                  ))}
                </g>
              );
            })}

            {/* Zoned floor pads */}
            {zones.map((zone) => {
              const poly = projectPoly(
                [
                  { x: zone.grid_x, y: zone.grid_y, z: 0.01 },
                  { x: zone.grid_x + zone.width, y: zone.grid_y, z: 0.01 },
                  { x: zone.grid_x + zone.width, y: zone.grid_y + zone.depth, z: 0.01 },
                  { x: zone.grid_x, y: zone.grid_y + zone.depth, z: 0.01 },
                ],
                ORIGIN_X,
                ORIGIN_Y
              );
              const cornerLabel = isoProject(
                zone.grid_x + 0.18,
                zone.grid_y + 0.32,
                0.02,
                ORIGIN_X,
                ORIGIN_Y
              );
              const strokeCol = ZONE_ACCENTS[zone.zone_type] || 'rgba(148, 163, 184, 0.24)';
              return (
                <g key={zone.zone_id} data-testid={`floor-zone-${zone.zone_id}`}>
                  <polygon
                    points={poly}
                    fill="rgba(35, 52, 77, 0.66)"
                    stroke={strokeCol}
                    strokeWidth="1.4"
                    strokeLinejoin="round"
                  />
                  <text
                    x={cornerLabel.x}
                    y={cornerLabel.y}
                    fill="#94a3b8"
                    fontSize="10.5"
                    fontWeight="600"
                    letterSpacing="0.04em"
                  >
                    {zone.name.toUpperCase()}
                  </text>
                </g>
              );
            })}

            {/* Subtle busway conduits linking adjacent zones */}
            {zones.length >= 2 && (
              <polyline
                points={toSvgPoints(
                  zones.map((z) =>
                    isoProject(
                      z.grid_x + z.width / 2,
                      z.grid_y + z.depth / 2,
                      0.015,
                      ORIGIN_X,
                      ORIGIN_Y
                    )
                  )
                )}
                fill="none"
                stroke="rgba(20, 184, 166, 0.25)"
                strokeWidth="1.6"
                strokeDasharray="6 4"
              />
            )}

            {/* Back-to-front sorted 3D equipment solids */}
            {sortedEquipment.map((item) => (
              <EquipmentFloorNode
                key={item.equipment_id}
                equipment={item}
                originX={ORIGIN_X}
                originY={ORIGIN_Y}
                isSelected={item.equipment_id === selectedEquipmentId}
                statusTone={statusByEquipmentId[item.equipment_id] || (item.is_illustrative ? 'illustrative' : 'connected')}
                onSelect={onSelectEquipment}
              />
            ))}
          </g>
        </svg>
      </div>

      <div className="floor-legend" aria-label="Floor status legend">
        <span className="legend-item">
          <span className="legend-dot legend-dot--teal" aria-hidden="true" />
          Monitored
        </span>
        <span className="legend-item">
          <span className="legend-dot legend-dot--amber" aria-hidden="true" />
          Older readings
        </span>
        <span className="legend-item">
          <span className="legend-dot legend-dot--red" aria-hidden="true" />
          Needs attention
        </span>
        <span className="legend-item">
          <span className="legend-dot legend-dot--dashed" aria-hidden="true" />
          Map only
        </span>
      </div>
    </section>
  );
}
