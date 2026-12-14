import React from 'react';
import { isoBoxFaces, isoProject, projectPoly, toSvgPoints } from './isoGeometry';

/**
 * Shared dark industrial shading palettes for equipment solids.
 */
function getPalette({ isSelected, isIllustrative, statusTone }) {
  if (isIllustrative) {
    return {
      top: isSelected ? '#849ac1' : '#5e708f',
      left: isSelected ? '#566a90' : '#394969',
      right: isSelected ? '#39496d' : '#2e3c59',
      stroke: isSelected ? '#a7bdff' : 'rgba(148, 163, 184, 0.42)',
      accent: isSelected ? '#a7bdff' : '#64748b',
      trim: isSelected ? '#5eead4' : '#475569',
      glow: isSelected ? 'rgba(20, 184, 166, 0.25)' : 'none',
    };
  }

  let statusAccent = '#14b8a6';
  if (statusTone === 'fault') {
    statusAccent = '#ef4444';
  } else if (statusTone === 'stale' || statusTone === 'warning') {
    statusAccent = '#f59e0b';
  } else if (statusTone === 'awaiting') {
    statusAccent = '#64748b';
  }

  return {
    top: isSelected ? '#aabde0' : '#8096bd',
    left: isSelected ? '#647da8' : '#536990',
    right: isSelected ? '#3c5079' : '#36476b',
    stroke: isSelected ? '#a7bdff' : 'rgba(203, 213, 225, 0.45)',
    accent: isSelected ? '#a7bdff' : statusAccent,
    trim: statusAccent,
    glow: isSelected ? 'rgba(20, 184, 166, 0.4)' : 'rgba(20, 184, 166, 0.14)',
  };
}

function IsoBox({ x, y, z, w, d, h, topFill, leftFill, rightFill, stroke, dashed }) {
  const faces = isoBoxFaces(x, y, z, w, d, h, 0, 0);
  const dashAttr = dashed ? '4 3' : undefined;
  return (
    <g>
      <polygon points={faces.top} fill={topFill} stroke={stroke} strokeWidth="1" strokeDasharray={dashAttr} strokeLinejoin="round" />
      <polygon points={faces.left} fill={leftFill} stroke={stroke} strokeWidth="1" strokeDasharray={dashAttr} strokeLinejoin="round" />
      <polygon points={faces.right} fill={rightFill} stroke={stroke} strokeWidth="1" strokeDasharray={dashAttr} strokeLinejoin="round" />
    </g>
  );
}

/**
 * Recognizable CNC Lathe enclosure with sliding machining bay window, rear cabinet, and operator HMI console.
 */
export function CncLatheModel({ palette, isIllustrative }) {
  const winPoints = projectPoly([
    { x: -0.35, y: 0.46, z: 0.42 },
    { x: 0.22, y: 0.46, z: 0.42 },
    { x: 0.22, y: 0.46, z: 0.94 },
    { x: -0.35, y: 0.46, z: 0.94 },
  ], 0, 0);

  const hmiScreen = projectPoly([
    { x: 0.36, y: 0.56, z: 0.48 },
    { x: 0.58, y: 0.56, z: 0.48 },
    { x: 0.58, y: 0.56, z: 0.78 },
    { x: 0.36, y: 0.56, z: 0.78 },
  ], 0, 0);

  return (
    <g>
      {/* Heavy bed base */}
      <IsoBox
        x={-0.62} y={-0.46} z={0} w={1.24} d={0.92} h={0.22}
        topFill={palette.left} leftFill={palette.right} rightFill="#0e141c"
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Main CNC upper enclosure */}
      <IsoBox
        x={-0.55} y={-0.42} z={0.22} w={0.92} d={0.86} h={0.86}
        topFill={palette.top} leftFill={palette.left} rightFill={palette.right}
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Side control cabinet & operator HMI */}
      <IsoBox
        x={0.35} y={-0.38} z={0.22} w={0.26} d={0.92} h={0.74}
        topFill={palette.top} leftFill={palette.left} rightFill={palette.right}
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Viewing window */}
      <polygon
        points={winPoints}
        fill={isIllustrative ? '#0f1722' : '#091926'}
        stroke={palette.trim}
        strokeWidth="1.2"
        strokeDasharray={isIllustrative ? '3 2' : undefined}
      />
      {/* Internal chuck silhouette */}
      <ellipse
        cx={isoProject(-0.08, 0.46, 0.66, 0, 0).x}
        cy={isoProject(-0.08, 0.46, 0.66, 0, 0).y}
        rx="8"
        ry="5"
        fill="none"
        stroke={palette.accent}
        strokeWidth="1.3"
      />
      {/* Operator control panel screen */}
      <polygon
        points={hmiScreen}
        fill="#07131a"
        stroke={palette.accent}
        strokeWidth="1.1"
      />
      {/* Status tower beacon */}
      <IsoBox
        x={0.42} y={-0.24} z={0.96} w={0.1} d={0.1} h={0.18}
        topFill={palette.accent} leftFill={palette.trim} rightFill={palette.right}
        stroke={palette.stroke} dashed={isIllustrative}
      />
    </g>
  );
}

/**
 * Industrial AC drive motor with mounting skid, ribbed stator housing, terminal box, and protruding drive shaft.
 */
export function MotorModel({ palette, isIllustrative }) {
  const endbellCenter = isoProject(-0.18, 0.0, 0.44, 0, 0);
  const frontCenter = isoProject(0.32, 0.0, 0.44, 0, 0);
  const shaftTip = isoProject(0.68, 0.0, 0.44, 0, 0);
  const bodyPoly = toSvgPoints([
    { x: endbellCenter.x - 4, y: endbellCenter.y - 16 },
    { x: frontCenter.x + 2, y: frontCenter.y - 16 },
    { x: frontCenter.x + 2, y: frontCenter.y + 15 },
    { x: endbellCenter.x - 4, y: endbellCenter.y + 15 },
  ]);

  return (
    <g>
      {/* Mounting skid feet */}
      <IsoBox
        x={-0.5} y={-0.36} z={0} w={1.0} d={0.72} h={0.16}
        topFill={palette.left} leftFill={palette.right} rightFill="#0c1219"
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Stator cylinder shell */}
      <polygon
        points={bodyPoly}
        fill={palette.left}
        stroke={palette.stroke}
        strokeWidth="1.1"
        strokeDasharray={isIllustrative ? '4 3' : undefined}
        strokeLinejoin="round"
      />
      {/* Cooling ribs along stator */}
      {[-0.08, 0.04, 0.16].map((rx) => {
        const p1 = isoProject(rx, -0.26, 0.56, 0, 0);
        const p2 = isoProject(rx, 0.24, 0.28, 0, 0);
        return (
          <line
            key={rx}
            x1={p1.x} y1={p1.y} x2={p2.x} y2={p2.y}
            stroke={palette.stroke}
            strokeWidth="1"
            opacity="0.65"
          />
        );
      })}
      {/* Drive-end bell disc */}
      <ellipse
        cx={frontCenter.x}
        cy={frontCenter.y}
        rx="13"
        ry="15"
        fill={palette.top}
        stroke={palette.stroke}
        strokeWidth="1.1"
        strokeDasharray={isIllustrative ? '3 2' : undefined}
      />
      {/* Protruding steel drive shaft */}
      <line
        x1={frontCenter.x + 1}
        y1={frontCenter.y}
        x2={shaftTip.x}
        y2={shaftTip.y}
        stroke="#cbd5e1"
        strokeWidth="6"
        strokeLinecap="round"
      />
      <line
        x1={frontCenter.x + 1}
        y1={frontCenter.y}
        x2={shaftTip.x}
        y2={shaftTip.y}
        stroke={palette.accent}
        strokeWidth="2"
        strokeLinecap="round"
      />
      {/* Top terminal junction box */}
      <IsoBox
        x={-0.14} y={-0.18} z={0.68} w={0.28} d={0.3} h={0.2}
        topFill={palette.top} leftFill={palette.left} rightFill={palette.right}
        stroke={palette.accent} dashed={isIllustrative}
      />
    </g>
  );
}

/**
 * Robotic handling cell with heavy pedestal, turret, articulated arm booms, and gripper head.
 */
export function RobotCellModel({ palette, isIllustrative }) {
  const waist = isoProject(0, 0, 0.45, 0, 0);
  const elbow = isoProject(-0.18, -0.22, 1.05, 0, 0);
  const wrist = isoProject(0.35, 0.12, 0.88, 0, 0);
  const jawA = isoProject(0.42, 0.2, 0.72, 0, 0);
  const jawB = isoProject(0.3, 0.05, 0.72, 0, 0);

  return (
    <g>
      {/* Safety pedestal base */}
      <IsoBox
        x={-0.44} y={-0.44} z={0} w={0.88} d={0.88} h={0.18}
        topFill={palette.left} leftFill={palette.right} rightFill="#0b1017"
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Turret housing */}
      <IsoBox
        x={-0.24} y={-0.24} z={0.18} w={0.48} d={0.48} h={0.32}
        topFill={palette.top} leftFill={palette.left} rightFill={palette.right}
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Lower arm boom */}
      <line
        x1={waist.x} y1={waist.y} x2={elbow.x} y2={elbow.y}
        stroke={palette.top} strokeWidth="9" strokeLinecap="round"
      />
      <line
        x1={waist.x} y1={waist.y} x2={elbow.x} y2={elbow.y}
        stroke={palette.stroke} strokeWidth="9" strokeLinecap="round" opacity="0.35"
      />
      {/* Upper arm boom */}
      <line
        x1={elbow.x} y1={elbow.y} x2={wrist.x} y2={wrist.y}
        stroke={palette.left} strokeWidth="7" strokeLinecap="round"
      />
      {/* Joint collars */}
      <circle cx={waist.x} cy={waist.y} r="5.5" fill={palette.accent} stroke="#0b0f14" strokeWidth="1.2" />
      <circle cx={elbow.x} cy={elbow.y} r="5" fill={palette.accent} stroke="#0b0f14" strokeWidth="1.2" />
      <circle cx={wrist.x} cy={wrist.y} r="4" fill="#cbd5e1" />
      {/* End-effector jaws */}
      <line x1={wrist.x} y1={wrist.y} x2={jawA.x} y2={jawA.y} stroke={palette.accent} strokeWidth="2.5" strokeLinecap="round" />
      <line x1={wrist.x} y1={wrist.y} x2={jawB.x} y2={jawB.y} stroke={palette.accent} strokeWidth="2.5" strokeLinecap="round" />
    </g>
  );
}

/**
 * Long production-line conveyor with stanchion legs, side rails, drive roller, and slatted belt markings.
 */
export function ConveyorModel({ palette, isIllustrative }) {
  const slatOffsets = [-1.45, -0.95, -0.45, 0.05, 0.55, 1.05, 1.55];
  return (
    <g>
      {/* Leg stanchions */}
      {[-1.55, 0.0, 1.55].map((lx) => (
        <IsoBox
          key={lx}
          x={lx - 0.14} y={-0.36} z={0} w={0.28} d={0.72} h={0.24}
          topFill={palette.right} leftFill="#0e141c" rightFill="#090e14"
          stroke={palette.stroke} dashed={isIllustrative}
        />
      ))}
      {/* Main belt deck */}
      <IsoBox
        x={-1.9} y={-0.4} z={0.24} w={3.8} d={0.8} h={0.14}
        topFill={palette.top} leftFill={palette.left} rightFill={palette.right}
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Guide rails */}
      <IsoBox
        x={-1.9} y={-0.42} z={0.38} w={3.8} d={0.07} h={0.08}
        topFill={palette.accent} leftFill={palette.left} rightFill={palette.right}
        stroke={palette.stroke} dashed={isIllustrative}
      />
      <IsoBox
        x={-1.9} y={0.35} z={0.38} w={3.8} d={0.07} h={0.08}
        topFill={palette.accent} leftFill={palette.left} rightFill={palette.right}
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Roller slats across top surface */}
      {slatOffsets.map((sx) => {
        const a = isoProject(sx, -0.32, 0.38, 0, 0);
        const b = isoProject(sx, 0.32, 0.38, 0, 0);
        return (
          <line
            key={sx}
            x1={a.x} y1={a.y} x2={b.x} y2={b.y}
            stroke={palette.trim}
            strokeWidth="1.2"
            opacity="0.7"
          />
        );
      })}
    </g>
  );
}

/**
 * Centrifugal fluid pump skid with baseplate, drive motor, coupling sleeve, and volute impeller casing + riser flange.
 */
export function PumpModel({ palette, isIllustrative }) {
  const volute = isoProject(0.28, 0.0, 0.44, 0, 0);
  const pipeTop = isoProject(0.28, 0.0, 0.96, 0, 0);
  return (
    <g>
      {/* Heavy steel skid base */}
      <IsoBox
        x={-0.66} y={-0.42} z={0} w={1.32} d={0.84} h={0.16}
        topFill={palette.left} leftFill={palette.right} rightFill="#0b1017"
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Coupled drive motor block */}
      <IsoBox
        x={-0.52} y={-0.25} z={0.16} w={0.56} d={0.5} h={0.44}
        topFill={palette.top} leftFill={palette.left} rightFill={palette.right}
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Coupling shaft */}
      <IsoBox
        x={0.04} y={-0.08} z={0.28} w={0.14} d={0.16} h={0.14}
        topFill="#cbd5e1" leftFill={palette.accent} rightFill={palette.right}
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Volute casing */}
      <ellipse
        cx={volute.x} cy={volute.y} rx="18" ry="18"
        fill={palette.top} stroke={palette.accent} strokeWidth="1.5"
        strokeDasharray={isIllustrative ? '3 2' : undefined}
      />
      <circle cx={volute.x} cy={volute.y} r="7" fill="#0d1720" stroke={palette.stroke} strokeWidth="1.1" />
      {/* Vertical discharge riser pipe & top flange */}
      <line x1={volute.x} y1={volute.y - 12} x2={pipeTop.x} y2={pipeTop.y} stroke={palette.top} strokeWidth="8" strokeLinecap="round" />
      <ellipse cx={pipeTop.x} cy={pipeTop.y} rx="9" ry="4.5" fill={palette.accent} stroke={palette.stroke} strokeWidth="1" />
    </g>
  );
}

/**
 * Industrial rotary air compressor assembly with cylindrical pressure vessel, twin finned block, and discharge header.
 */
export function CompressorModel({ palette, isIllustrative }) {
  const tankLeft = isoProject(-0.32, 0.0, 0.34, 0, 0);
  const tankRight = isoProject(0.38, 0.0, 0.34, 0, 0);
  const tankShell = toSvgPoints([
    { x: tankLeft.x - 4, y: tankLeft.y - 15 },
    { x: tankRight.x + 2, y: tankRight.y - 15 },
    { x: tankRight.x + 2, y: tankRight.y + 15 },
    { x: tankLeft.x - 4, y: tankLeft.y + 15 },
  ]);
  return (
    <g>
      {/* Skid base */}
      <IsoBox
        x={-0.68} y={-0.44} z={0} w={1.36} d={0.88} h={0.14}
        topFill={palette.left} leftFill={palette.right} rightFill="#0b1017"
        stroke={palette.stroke} dashed={isIllustrative}
      />
      {/* Receiver vessel cylinder */}
      <polygon
        points={tankShell}
        fill={palette.left} stroke={palette.stroke} strokeWidth="1.1"
        strokeDasharray={isIllustrative ? '4 3' : undefined}
      />
      <ellipse cx={tankRight.x} cy={tankRight.y} rx="13" ry="15" fill={palette.top} stroke={palette.stroke} strokeWidth="1.1" />
      {/* Mounted compression block & cooler stack */}
      <IsoBox
        x={-0.38} y={-0.28} z={0.48} w={0.58} d={0.56} h={0.46}
        topFill={palette.top} leftFill={palette.left} rightFill={palette.right}
        stroke={palette.accent} dashed={isIllustrative}
      />
      {/* Pressure manifold gauge cap */}
      <IsoBox
        x={0.26} y={-0.16} z={0.52} w={0.22} d={0.32} h={0.22}
        topFill={palette.accent} leftFill={palette.trim} rightFill={palette.right}
        stroke={palette.stroke} dashed={isIllustrative}
      />
    </g>
  );
}

/**
 * Render an isometric equipment item complete with floor pad, selection ring, 3D model, and accessible non-color badge.
 */
export function EquipmentFloorNode({
  equipment,
  originX,
  originY,
  isSelected,
  statusTone,
  onSelect,
}) {
  const pos = isoProject(equipment.pos_x, equipment.pos_y, 0, originX, originY);
  const palette = getPalette({
    isSelected,
    isIllustrative: equipment.is_illustrative,
    statusTone,
  });

  const isWide = equipment.equipment_type === 'conveyor';
  const padW = isWide ? 4.2 : 1.7;
  const padD = isWide ? 1.25 : 1.35;
  const padPoly = projectPoly([
    { x: -padW / 2, y: -padD / 2, z: 0.02 },
    { x: padW / 2, y: -padD / 2, z: 0.02 },
    { x: padW / 2, y: padD / 2, z: 0.02 },
    { x: -padW / 2, y: padD / 2, z: 0.02 },
  ], 0, 0);

  let ModelComponent = MotorModel;
  switch (equipment.equipment_type) {
    case 'cnc_lathe':
      ModelComponent = CncLatheModel;
      break;
    case 'robot_cell':
      ModelComponent = RobotCellModel;
      break;
    case 'conveyor':
      ModelComponent = ConveyorModel;
      break;
    case 'pump':
      ModelComponent = PumpModel;
      break;
    case 'compressor':
      ModelComponent = CompressorModel;
      break;
    case 'motor':
    default:
      ModelComponent = MotorModel;
      break;
  }

  let badgeText = equipment.is_illustrative ? 'ILLUSTRATIVE' : 'CONNECTED';
  if (!equipment.is_illustrative) {
    if (statusTone === 'fault') badgeText = 'FAULT';
    else if (statusTone === 'stale') badgeText = 'STALE';
    else if (statusTone === 'awaiting') badgeText = 'AWAITING';
  }

  const labelPos = isoProject(0, 0, isWide ? 0.65 : 1.32, 0, 0);

  const handleKeyDown = (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      onSelect(equipment.equipment_id);
    }
  };

  return (
    <g
      transform={`translate(${pos.x.toFixed(1)}, ${pos.y.toFixed(1)})`}
      className={`floor-equipment-node ${isSelected ? 'is-selected' : ''} ${equipment.is_illustrative ? 'is-illustrative' : 'is-connected'}`}
      data-testid={`floor-node-${equipment.equipment_id}`}
      tabIndex={0}
      role="button"
      aria-pressed={isSelected}
      aria-label={`${equipment.display_name} (${equipment.zone_label || equipment.zone_id}) - ${badgeText}`}
      onClick={() => onSelect(equipment.equipment_id)}
      onKeyDown={handleKeyDown}
    >
      {/* Subtle selection glow plinth */}
      <polygon
        points={padPoly}
        fill={isSelected ? 'rgba(118, 153, 255, 0.38)' : 'rgba(15, 23, 42, 0.65)'}
        stroke={isSelected ? '#a7bdff' : palette.stroke}
        strokeWidth={isSelected ? '2' : '1'}
        strokeDasharray={equipment.is_illustrative ? '4 3' : undefined}
        strokeLinejoin="round"
      />

      <ModelComponent palette={palette} isIllustrative={equipment.is_illustrative} />

      <g transform={`translate(${labelPos.x.toFixed(1)}, ${(labelPos.y - 10).toFixed(1)})`}>
        <path className="floor-marker-stem" d="M0 0 V14" stroke={palette.accent} strokeWidth="1.3" />
        <circle className="floor-marker-dot" cx="0" cy="0" r="6.6" fill="#192645" stroke={palette.accent} strokeWidth="1.4" />
        <circle className="floor-marker-dot" cx="0" cy="0" r="2.6" fill={palette.accent} />
        <g className="floor-marker-label" transform="translate(0,-8)">
        <rect
          x="-68"
          y="-20"
          width="136"
          height="24"
          rx="4"
          fill={isSelected ? '#0f292e' : '#0f1620'}
          stroke={isSelected ? '#a7bdff' : palette.trim}
          strokeWidth={isSelected ? '1.3' : '0.8'}
          strokeDasharray={equipment.is_illustrative ? '3 2' : undefined}
        />
        <text
          x="0"
          y="-9"
          textAnchor="middle"
          fill="#f1f5f9"
          fontSize="9.5"
          fontWeight="600"
        >
          {equipment.display_name.length > 21
            ? `${equipment.display_name.slice(0, 20)}...`
            : equipment.display_name}
        </text>
        <text
          x="0"
          y="0"
          textAnchor="middle"
          fill={palette.accent}
          fontSize="7.5"
          fontWeight="700"
          letterSpacing="0.06em"
        >
          {badgeText}
        </text>
        </g>
      </g>
    </g>
  );
}
