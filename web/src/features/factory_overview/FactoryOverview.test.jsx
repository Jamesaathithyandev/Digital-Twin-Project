import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, fireEvent, cleanup } from '@testing-library/react';
import { FactoryOverview } from './FactoryOverview';

const FACTORY_1_META = {
  factory_id: 'factory-machining-north',
  display_name: 'North Precision Machining Plant',
  plant_type: 'machining',
  description: 'High-speed CNC turning & robotic handling.',
  floor_columns: 12,
  floor_rows: 8,
  equipment_count: 3,
  connected_twin_count: 1,
  zones: [
    { zone_id: 'zone-spindle', name: 'Zone A · Spindle Bay', zone_type: 'machining', grid_x: 0.6, grid_y: 0.8, width: 4.6, depth: 3.2 },
    { zone_id: 'zone-robotics', name: 'Zone B · Robotic Handling', zone_type: 'automation', grid_x: 6.0, grid_y: 0.8, width: 4.8, depth: 3.2 },
  ],
};

const FACTORY_2_META = {
  factory_id: 'factory-utilities-west',
  display_name: 'West Utilities & Compression Plant',
  plant_type: 'utilities',
  description: 'Coolant pump skid and compressed air bay.',
  floor_columns: 12,
  floor_rows: 8,
  equipment_count: 2,
  connected_twin_count: 1,
  zones: [
    { zone_id: 'zone-pumps', name: 'Zone A · Coolant Pump Skid', zone_type: 'hydraulics', grid_x: 0.6, grid_y: 0.8, width: 4.6, depth: 3.3 },
  ],
};

const FACTORY_1_EQUIPMENT = [
  {
    equipment_id: 'eq-cnc-lathe-01',
    factory_id: 'factory-machining-north',
    display_name: 'CNC Lathe #1 (Spindle Twin)',
    equipment_type: 'cnc_lathe',
    zone_id: 'zone-spindle',
    zone_label: 'Zone A · Spindle Bay',
    pos_x: 2.1,
    pos_y: 2.2,
    rotation_deg: 0,
    twin_machine_id: 'machine-lathe-01',
    twin_role_note: 'CNC Lathe enclosure representing connected spindle drive motor twin (machine-lathe-01).',
    is_illustrative: false,
    supported_channels: ['rpm', 'temperature', 'vibration', 'current'],
  },
  {
    equipment_id: 'eq-robot-mach-01',
    factory_id: 'factory-machining-north',
    display_name: 'Gantry Loading Robot R-1',
    equipment_type: 'robot_cell',
    zone_id: 'zone-robotics',
    zone_label: 'Zone B · Robotic Handling',
    pos_x: 7.5,
    pos_y: 2.2,
    rotation_deg: 0,
    twin_machine_id: null,
    twin_role_note: 'Illustrative robotic cell visual. No telemetry source connected.',
    is_illustrative: true,
    supported_channels: [],
  },
];

const FACTORY_2_EQUIPMENT = [
  {
    equipment_id: 'eq-pump-drive-01',
    factory_id: 'factory-utilities-west',
    display_name: 'Coolant Pump Drive #1',
    equipment_type: 'pump',
    zone_id: 'zone-pumps',
    zone_label: 'Zone A · Coolant Pump Skid',
    pos_x: 2.2,
    pos_y: 2.3,
    rotation_deg: 0,
    twin_machine_id: 'machine-pump-drive-01',
    twin_role_note: 'Pump skid representing connected coolant pump motor twin (machine-pump-drive-01).',
    is_illustrative: false,
    supported_channels: ['rpm', 'temperature', 'vibration'],
  },
];

function mockStandardRoutes(url) {
  const urlStr = String(url);
  if (urlStr.endsWith('/v1/factories')) {
    return Promise.resolve({
      ok: true,
      json: async () => ({ factories: [FACTORY_1_META, FACTORY_2_META] }),
    });
  }
  if (urlStr.includes('/v1/factories/factory-machining-north')) {
    return Promise.resolve({
      ok: true,
      json: async () => ({ factory: FACTORY_1_META, equipment: FACTORY_1_EQUIPMENT }),
    });
  }
  if (urlStr.includes('/v1/factories/factory-utilities-west')) {
    return Promise.resolve({
      ok: true,
      json: async () => ({ factory: FACTORY_2_META, equipment: FACTORY_2_EQUIPMENT }),
    });
  }
  if (urlStr.includes('/v1/machines/machine-lathe-01/twin')) {
    return Promise.resolve({
      ok: true,
      json: async () => ({
        machine_id: 'machine-lathe-01',
        channels: {
          rpm: { channel: 'rpm', value: 1750, unit: 'RPM', observed_at: '2026-12-13T12:00:00Z', freshness: 'fresh', source_id: 'sensor-sim-01', provenance: 'simulated' },
          temperature: { channel: 'temperature', value: 65, unit: '°C', observed_at: '2026-12-13T12:00:00Z', freshness: 'fresh', source_id: 'sensor-sim-01', provenance: 'simulated' },
        },
      }),
    });
  }
  if (urlStr.includes('/v1/machines/machine-lathe-01/telemetry/history')) {
    return Promise.resolve({
      ok: true,
      json: async () => ({
        machine_id: 'machine-lathe-01',
        run_scope: 'live',
        supported_channels: ['rpm', 'temperature'],
        channels: {
          rpm: [
            { event_id: 'e1', value: 1740, unit: 'RPM', observed_at: '2026-12-13T11:58:00Z', provenance: 'simulated', source_id: 'sensor-sim-01' },
            { event_id: 'e2', value: 1750, unit: 'RPM', observed_at: '2026-12-13T12:00:00Z', provenance: 'simulated', source_id: 'sensor-sim-01' },
          ],
          temperature: [
            { event_id: 't1', value: 64.2, unit: '°C', observed_at: '2026-12-13T11:58:00Z', provenance: 'simulated', source_id: 'sensor-sim-01' },
            { event_id: 't2', value: 65.0, unit: '°C', observed_at: '2026-12-13T12:00:00Z', provenance: 'simulated', source_id: 'sensor-sim-01' },
          ],
        },
      }),
    });
  }
  if (urlStr.includes('/v1/machines/machine-pump-drive-01/twin')) {
    return Promise.resolve({
      ok: true,
      json: async () => ({
        machine_id: 'machine-pump-drive-01',
        channels: {
          rpm: { channel: 'rpm', value: 2920, unit: 'RPM', observed_at: '2026-12-13T12:00:00Z', freshness: 'fresh', source_id: 'sensor-pump-01', provenance: 'simulated' },
        },
      }),
    });
  }
  if (urlStr.includes('/v1/machines/machine-pump-drive-01/telemetry/history')) {
    return Promise.resolve({
      ok: true,
      json: async () => ({
        machine_id: 'machine-pump-drive-01',
        run_scope: 'live',
        supported_channels: ['rpm', 'temperature', 'vibration'],
        channels: { rpm: [], temperature: [], vibration: [] },
      }),
    });
  }
  return Promise.reject(new Error(`Unhandled fetch url: ${urlStr}`));
}

describe('FactoryOverview', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    global.fetch = originalFetch;
  });

  it('synchronizes floor and equipment list selection and distinguishes illustrative vs twin equipment', async () => {
    global.fetch = vi.fn().mockImplementation(mockStandardRoutes);

    render(<FactoryOverview sessionToken="token-admin-motorcorp" />);

    await waitFor(
      () => {
        expect(screen.getByTestId('detail-equipment-name')).toHaveTextContent('CNC Lathe #1 (Spindle Twin)');
        expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
        expect(screen.queryByText('Reading history')).toBeNull();
      },
      { timeout: 4000 }
    );

    expect(global.fetch.mock.calls.some(([url]) => String(url).includes('/telemetry/history'))).toBe(false);

    // Click illustrative Robot Cell in the equipment list -> synchronizes floor node & disables telemetry
    fireEvent.click(screen.getByTestId('equipment-list-item-eq-robot-mach-01'));

    expect(screen.getByTestId('detail-equipment-name')).toHaveTextContent('Gantry Loading Robot R-1');
    expect(screen.getByTestId('illustrative-only-notice')).toBeInTheDocument();
    expect(screen.getByTestId('factory-floor-canvas')).toBeInTheDocument();
    expect(screen.getByTestId('equipment-list-panel')).toBeInTheDocument();
    expect(screen.queryByTestId('value-rpm')).toBeNull();

    // A list selection also selects its floor pin.
    expect(screen.getByTestId('floor-node-eq-robot-mach-01')).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByTestId('floor-node-eq-cnc-lathe-01'));
    expect(screen.getByTestId('equipment-list-item-eq-cnc-lathe-01')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByTestId('machine-focus')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Machine history' }));

    await waitFor(
      () => {
        expect(screen.getByTestId('machine-focus')).toBeInTheDocument();
        expect(screen.getByTestId('history-chart-populated')).toBeInTheDocument();
        expect(screen.getByTestId('detail-role-note')).toHaveTextContent(/spindle drive motor twin/i);
        expect(screen.queryByTestId('equipment-list-item-eq-cnc-lathe-01')).toBeNull();
        expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
      },
      { timeout: 4000 }
    );
  });

  it('atomically switches factories, immediately clears old detail, shows unsupported channels, and ignores late superseded responses', async () => {
    let resolveLateMachiningFloor;
    const lateMachiningPromise = new Promise((resolve) => {
      resolveLateMachiningFloor = resolve;
    });
    let floorFetchCount = 0;

    global.fetch = vi.fn().mockImplementation((url) => {
      const urlStr = String(url);
      if (urlStr.includes('/v1/factories/factory-machining-north')) {
        floorFetchCount += 1;
        if (floorFetchCount === 1) {
          return mockStandardRoutes(url);
        }
        return lateMachiningPromise;
      }
      return mockStandardRoutes(url);
    });

    render(<FactoryOverview sessionToken="token-admin-motorcorp" />);

    await waitFor(
      () => {
        expect(screen.getByTestId('floor-factory-name')).toHaveTextContent('North Precision Machining Plant');
        expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
      },
      { timeout: 4000 }
    );

    // Switch to Utilities factory
    fireEvent.click(screen.getByTestId('factory-tab-factory-utilities-west'));

    await waitFor(
      () => {
        expect(screen.getByTestId('floor-factory-name')).toHaveTextContent('West Utilities & Compression Plant');
        expect(screen.getByTestId('detail-equipment-name')).toHaveTextContent('Coolant Pump Drive #1');
        expect(screen.getByTestId('value-rpm')).toHaveTextContent('2920 RPM');
        expect(screen.queryByText('Reading history')).toBeNull();
      },
      { timeout: 4000 }
    );

    fireEvent.click(screen.getByRole('button', { name: 'Machine history' }));
    expect(screen.getByTestId('unsupported-signal-current')).toHaveTextContent(/Unavailable — Not Wired/i);
    await screen.findByTestId('history-empty');
    fireEvent.click(screen.getByRole('button', { name: /Back to factory/i }));
    expect(screen.getByRole('button', { name: 'Machine history' })).toHaveFocus();

    // Now test late-response race: click back to Machining (pending), then immediately switch to Utilities
    fireEvent.click(screen.getByTestId('factory-tab-factory-machining-north'));
    // Immediately prior Utilities details cleared synchronously while loading
    expect(screen.queryByTestId('value-rpm')).toBeNull();

    fireEvent.click(screen.getByTestId('factory-tab-factory-utilities-west'));
    await waitFor(() => {
      expect(screen.getByTestId('floor-factory-name')).toHaveTextContent('West Utilities & Compression Plant');
    });

    // Resolve the stale Machining response late -> MUST NOT overwrite Utilities!
    resolveLateMachiningFloor({
      ok: true,
      json: async () => ({ factory: FACTORY_1_META, equipment: FACTORY_1_EQUIPMENT }),
    });

    await waitFor(() => {
      expect(screen.getByTestId('floor-factory-name')).toHaveTextContent('West Utilities & Compression Plant');
      expect(screen.getByTestId('detail-equipment-name')).toHaveTextContent('Coolant Pump Drive #1');
    });
  });

  it('clears prior factories and shows access denied on unauthorized session tokens', async () => {
    global.fetch = vi.fn().mockImplementation((url, opts) => {
      if (opts?.headers?.Authorization === 'Bearer invalid-token') {
        return Promise.resolve({ ok: false, status: 401, json: async () => ({ error: 'Access denied' }) });
      }
      return mockStandardRoutes(url);
    });

    const { rerender } = render(<FactoryOverview sessionToken="token-admin-motorcorp" />);
    await waitFor(() => {
      expect(screen.getByTestId('floor-factory-name')).toHaveTextContent('North Precision Machining Plant');
    });

    rerender(<FactoryOverview sessionToken="invalid-token" />);

    expect(screen.queryByTestId('floor-factory-name')).toBeNull();
    await waitFor(() => {
      expect(screen.getByTestId('factory-overview-error')).toHaveTextContent(/Access denied/i);
    });
  });
});
