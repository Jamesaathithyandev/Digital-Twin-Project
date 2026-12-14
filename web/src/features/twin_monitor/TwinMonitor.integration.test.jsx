import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { TwinMonitor } from './TwinMonitor';

const LIVE_BACKEND_URL = process.env.CDT_TEST_API_URL || 'http://127.0.0.1:18090';

describe('TwinMonitor live integration tests against running backend server', () => {
  it('loads authorized twin state with all 4 channels from live backend', async () => {
    render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="token-admin-motorcorp"
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    // Initial loading indicator
    expect(screen.getByRole('status')).toBeInTheDocument();

    // Wait for live data to load from backend
    await waitFor(() => {
      expect(screen.getByTestId('channel-rpm')).toBeInTheDocument();
    });

    // Verify all four channels are populated with live backend values
    expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
    expect(screen.getByTestId('freshness-rpm')).toHaveTextContent(/Fresh|Stale/);
    expect(screen.getByTestId('provenance-rpm')).toHaveTextContent('simulated');

    expect(screen.getByTestId('value-temperature')).toHaveTextContent('65 °C');
    expect(screen.getByTestId('freshness-temperature')).toHaveTextContent(/Fresh|Stale/);
    expect(screen.getByTestId('provenance-temperature')).toHaveTextContent('simulated');

    expect(screen.getByTestId('value-vibration')).toHaveTextContent('2.8 m/s²');
    expect(screen.getByTestId('freshness-vibration')).toHaveTextContent(/Fresh|Stale/);
    expect(screen.getByTestId('provenance-vibration')).toHaveTextContent('simulated');

    expect(screen.getByTestId('value-current')).toHaveTextContent('9.4 A');
    expect(screen.getByTestId('freshness-current')).toHaveTextContent(/Fresh|Stale/);
    expect(screen.getByTestId('provenance-current')).toHaveTextContent('simulated');
  });

  it('displays generic access error and wipes previous machine data when switched to a foreign machine', async () => {
    const { rerender } = render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="token-admin-motorcorp"
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    // Wait for authorized machine to load
    await waitFor(() => {
      expect(screen.getByTestId('channel-rpm')).toBeInTheDocument();
    });
    expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');

    // Switch to foreign machine belonging to another organization
    rerender(
      <TwinMonitor
        machineId="machine-foreign-02"
        sessionToken="token-admin-motorcorp"
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    // Wait for error banner
    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeInTheDocument();
    });

    expect(screen.getByRole('alert')).toHaveTextContent('Machine not found or access denied');

    // Crucial requirement: a denied request displays NO previous machine data
    expect(screen.queryByTestId('twin-channels-grid')).not.toBeInTheDocument();
    expect(screen.queryByTestId('channel-rpm')).not.toBeInTheDocument();
    expect(screen.queryByTestId('value-rpm')).not.toBeInTheDocument();
    expect(screen.queryByTestId('channel-temperature')).not.toBeInTheDocument();
    expect(screen.queryByTestId('channel-vibration')).not.toBeInTheDocument();
    expect(screen.queryByTestId('channel-current')).not.toBeInTheDocument();
  });

  it('displays generic access error and wipes previous machine data on invalid session token', async () => {
    const { rerender } = render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="token-admin-motorcorp"
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('channel-rpm')).toBeInTheDocument();
    });

    // Provide invalid session token
    rerender(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="invalid-token-xyz"
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeInTheDocument();
    });

    expect(screen.getByRole('alert')).toHaveTextContent('Machine not found or access denied');
    expect(screen.queryByTestId('twin-channels-grid')).not.toBeInTheDocument();
    expect(screen.queryByTestId('channel-rpm')).not.toBeInTheDocument();
  });

  it('displays awaiting_data channels for a registered motor with no telemetry ingested yet', async () => {
    render(
      <TwinMonitor
        machineId="machine-new-standby"
        sessionToken="token-admin-motorcorp"
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('channel-rpm')).toBeInTheDocument();
    });

    expect(screen.getByTestId('value-rpm')).toHaveTextContent('Unavailable (RPM)');
    expect(screen.getByTestId('freshness-rpm')).toHaveTextContent('Awaiting Data');

    expect(screen.getByTestId('value-temperature')).toHaveTextContent('Unavailable (°C)');
    expect(screen.getByTestId('freshness-temperature')).toHaveTextContent('Awaiting Data');

    expect(screen.getByTestId('value-vibration')).toHaveTextContent('Unavailable (m/s²)');
    expect(screen.getByTestId('freshness-vibration')).toHaveTextContent('Awaiting Data');

    expect(screen.getByTestId('value-current')).toHaveTextContent('Unavailable (A)');
    expect(screen.getByTestId('freshness-current')).toHaveTextContent('Awaiting Data');
  });
});
