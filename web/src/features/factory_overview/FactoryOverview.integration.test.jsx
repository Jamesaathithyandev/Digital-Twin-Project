import React from 'react';
import { describe, it, expect, afterEach } from 'vitest';
import { render, screen, waitFor, fireEvent, cleanup } from '@testing-library/react';
import { FactoryOverview } from './FactoryOverview';

const LIVE_BACKEND_URL = process.env.CDT_TEST_API_URL || 'http://127.0.0.1:18090';

describe('FactoryOverview live integration against seeded backend', () => {
  afterEach(() => {
    cleanup();
  });

  it('loads two MotorCorp factories, switches between them cleanly, and verifies foreign tenant denial', async () => {
    const { rerender } = render(
      <FactoryOverview sessionToken="token-admin-motorcorp" apiBaseUrl={LIVE_BACKEND_URL} />
    );

    // 1. Default Factory 1: North Precision Machining Plant & CNC Lathe #1 connected twin
    await waitFor(
      () => {
        expect(screen.getByTestId('factory-tab-factory-machining-north')).toBeInTheDocument();
        expect(screen.getByTestId('factory-tab-factory-utilities-west')).toBeInTheDocument();
        expect(screen.getByTestId('floor-factory-name')).toHaveTextContent('North Precision Machining Plant');
        expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
        expect(screen.queryByText('Reading history')).toBeNull();
      },
      { timeout: 5000 }
    );

    // 2. Click illustrative equipment in list and confirm no telemetry
    fireEvent.click(screen.getByTestId('equipment-list-item-eq-robot-mach-01'));
    expect(screen.getByTestId('illustrative-only-notice')).toBeInTheDocument();

    // Switch factory directly from the equipment preview.
    fireEvent.click(screen.getByTestId('factory-tab-factory-utilities-west'));

    await waitFor(
      () => {
        expect(screen.getByTestId('floor-factory-name')).toHaveTextContent('West Utilities & Compression Plant');
        expect(screen.getByTestId('detail-equipment-name')).toHaveTextContent('Coolant Pump Drive #1');
        expect(screen.getByTestId('value-rpm')).toHaveTextContent('2920 RPM');
        expect(screen.getByTestId('value-current')).toHaveTextContent('Unavailable');
      },
      { timeout: 5000 }
    );

    // Inspect stale compressor telemetry on Factory 2
    fireEvent.click(screen.getByTestId('floor-node-eq-compressor-02'));
    await waitFor(
      () => {
        expect(screen.getByTestId('detail-equipment-name')).toHaveTextContent('Plant Air Compressor #2');
        expect(screen.getByTestId('freshness-temperature')).toHaveTextContent(/Stale/i);
        expect(screen.getByTestId('value-temperature')).toHaveTextContent('73.5 °C');
      },
      { timeout: 5000 }
    );

    // 4. Switching to ForeignCorp exposes only Foreign Press Plant (never MotorCorp sites)
    rerender(<FactoryOverview sessionToken="token-admin-foreign" apiBaseUrl={LIVE_BACKEND_URL} />);
    await waitFor(
      () => {
        expect(screen.getByTestId('factory-tab-factory-foreign-press')).toBeInTheDocument();
        expect(screen.queryByTestId('factory-tab-factory-machining-north')).toBeNull();
      },
      { timeout: 5000 }
    );

    // 5. Invalid token clears prior UI cleanly and reports access error
    rerender(<FactoryOverview sessionToken="invalid-token-xyz" apiBaseUrl={LIVE_BACKEND_URL} />);
    await waitFor(
      () => {
        expect(screen.getByTestId('factory-overview-error')).toBeInTheDocument();
      },
      { timeout: 5000 }
    );
  });
});
