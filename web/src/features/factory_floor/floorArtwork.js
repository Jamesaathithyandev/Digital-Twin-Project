export const floorArtwork = {
  'factory-machining-north': {
    image: '/floors/machining.webp',
    pins: {
      'eq-cnc-lathe-01': [32, 49],
      'eq-spindle-standby-02': [59, 46],
      'eq-robot-mach-01': [64, 29],
      'eq-cnc-lathe-03': [83, 24],
      'eq-conveyor-mach-01': [51, 65],
    },
  },
  'factory-utilities-west': {
    image: '/floors/utilities.webp',
    pins: {
      'eq-pump-drive-01': [30, 66],
      'eq-pump-motor-aux': [44, 44],
      'eq-compressor-02': [77, 20],
      'eq-utility-conveyor-01': [61, 73],
    },
  },
  'factory-foreign-press': {
    image: '/floors/press.webp',
    pins: { 'eq-foreign-press-02': [67, 43] },
  },
};

const names = {
  'eq-cnc-lathe-01': 'CNC lathe 01',
  'eq-spindle-standby-02': 'Standby motor',
  'eq-robot-mach-01': 'Loading robot',
  'eq-cnc-lathe-03': 'CNC cell 02',
  'eq-conveyor-mach-01': 'Pallet conveyor',
  'eq-pump-drive-01': 'Coolant pump',
  'eq-pump-motor-aux': 'Booster motor',
  'eq-compressor-02': 'Air compressor',
  'eq-utility-conveyor-01': 'Return header',
};

export function equipmentName(item) {
  return names[item.equipment_id] || item.display_name;
}

export function equipmentPortrait(item) {
  if (item.equipment_id === 'eq-utility-conveyor-01') return '/floors/header.webp';
  if (['cnc_lathe', 'motor', 'robot_cell', 'conveyor', 'pump', 'compressor'].includes(item.equipment_type)) {
    return '/floors/' + item.equipment_type + '.webp';
  }
  return null;
}
