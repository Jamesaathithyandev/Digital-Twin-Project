import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
import { TwinMonitor } from './TwinMonitor';

describe('TwinMonitor Component', () => {
  const mockAuthorizedTwinResponse = {
    machine_id: 'machine-lathe-01',
    channels: {
      rpm: {
        channel: 'rpm',
        value: 1750.0,
        unit: 'RPM',
        observed_at: '2026-11-24T16:00:00Z',
        freshness: 'fresh',
        source_id: 'sensor-sim-01',
        provenance: 'simulated',
        source_provenance: 'simulated',
      },
      temperature: {
        channel: 'temperature',
        value: 65.0,
        unit: '°C',
        observed_at: '2026-11-24T16:00:01Z',
        freshness: 'fresh',
        source_id: 'sensor-sim-01',
        provenance: 'simulated',
        source_provenance: 'simulated',
      },
      vibration: {
        channel: 'vibration',
        value: 2.8,
        unit: 'm/s²',
        observed_at: '2026-11-24T16:00:02Z',
        freshness: 'fresh',
        source_id: 'sensor-sim-01',
        provenance: 'simulated',
        source_provenance: 'simulated',
      },
      current: {
        channel: 'current',
        value: 9.4,
        unit: 'A',
        observed_at: '2026-11-24T16:00:03Z',
        freshness: 'fresh',
        source_id: 'sensor-sim-01',
        provenance: 'simulated',
        source_provenance: 'simulated',
      },
    },
  };

  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    global.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('displays loading state during fetch', async () => {
    let resolveFetch;
    const fetchPromise = new Promise((resolve) => {
      resolveFetch = resolve;
    });

    global.fetch = vi.fn().mockImplementation(() => fetchPromise);

    render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="test-token-123"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    expect(screen.getByRole('status')).toBeInTheDocument();
    expect(screen.getByText(/loading live motor twin telemetry/i)).toBeInTheDocument();

    await act(async () => {
      resolveFetch({
        ok: true,
        json: async () => mockAuthorizedTwinResponse,
      });
    });

    await waitFor(() => {
      expect(screen.queryByRole('status')).not.toBeInTheDocument();
    });
  });

  it('loads and displays all four channels with values, units, timestamps, freshness, and provenance', async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => mockAuthorizedTwinResponse,
    });

    render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="test-token-admin"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    // Wait for channels grid to load
    await waitFor(() => {
      expect(screen.getByTestId('twin-channels-grid')).toBeInTheDocument();
    });

    // 1. RPM
    expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
    expect(screen.getByTestId('freshness-rpm')).toHaveTextContent('Fresh');
    expect(screen.getByTestId('time-rpm')).toHaveTextContent('2026-11-24T16:00:00Z');
    expect(screen.getByTestId('provenance-rpm')).toHaveTextContent('simulated');

    // 2. Temperature
    expect(screen.getByTestId('value-temperature')).toHaveTextContent('65 °C');
    expect(screen.getByTestId('freshness-temperature')).toHaveTextContent('Fresh');
    expect(screen.getByTestId('time-temperature')).toHaveTextContent('2026-11-24T16:00:01Z');
    expect(screen.getByTestId('provenance-temperature')).toHaveTextContent('simulated');

    // 3. Vibration
    expect(screen.getByTestId('value-vibration')).toHaveTextContent('2.8 m/s²');
    expect(screen.getByTestId('freshness-vibration')).toHaveTextContent('Fresh');
    expect(screen.getByTestId('time-vibration')).toHaveTextContent('2026-11-24T16:00:02Z');
    expect(screen.getByTestId('provenance-vibration')).toHaveTextContent('simulated');

    // 4. Current
    expect(screen.getByTestId('value-current')).toHaveTextContent('9.4 A');
    expect(screen.getByTestId('freshness-current')).toHaveTextContent('Fresh');
    expect(screen.getByTestId('time-current')).toHaveTextContent('2026-11-24T16:00:03Z');
    expect(screen.getByTestId('provenance-current')).toHaveTextContent('simulated');
  });

  it('keeps valid zero readings distinct from unavailable readings', async () => {
    const zeroAndUnavailableResponse = {
      machine_id: 'machine-lathe-01',
      channels: {
        rpm: {
          channel: 'rpm',
          value: 0, // Valid stationary reading
          unit: 'RPM',
          observed_at: '2026-11-24T16:00:00Z',
          freshness: 'fresh',
          source_provenance: 'simulated',
        },
        temperature: {
          channel: 'temperature',
          value: 0.0, // Valid 0 deg C
          unit: '°C',
          observed_at: '2026-11-24T16:00:01Z',
          freshness: 'fresh',
          source_provenance: 'simulated',
        },
        vibration: {
          channel: 'vibration',
          value: null, // Awaiting data
          unit: 'm/s²',
          observed_at: '',
          freshness: 'awaiting_data',
          source_provenance: 'simulated',
        },
        current: {
          channel: 'current',
          value: 0, // Valid 0 A (idle)
          unit: 'A',
          observed_at: '2026-11-24T16:00:03Z',
          freshness: 'fresh',
          source_provenance: 'simulated',
        },
      },
    };

    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => zeroAndUnavailableResponse,
    });

    render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="test-token"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('twin-channels-grid')).toBeInTheDocument();
    });

    // Zero values are rendered as numeric "0" with unit
    expect(screen.getByTestId('value-rpm')).toHaveTextContent('0 RPM');
    expect(screen.getByTestId('value-rpm')).not.toHaveTextContent(/unavailable/i);

    expect(screen.getByTestId('value-temperature')).toHaveTextContent('0 °C');
    expect(screen.getByTestId('value-temperature')).not.toHaveTextContent(/unavailable/i);

    expect(screen.getByTestId('value-current')).toHaveTextContent('0 A');
    expect(screen.getByTestId('value-current')).not.toHaveTextContent(/unavailable/i);

    // Unavailable reading is clearly labeled Unavailable
    expect(screen.getByTestId('value-vibration')).toHaveTextContent('Unavailable (m/s²)');
    expect(screen.getByTestId('freshness-vibration')).toHaveTextContent('Awaiting Data');
  });

  it('sends session token strictly in the Authorization header and keeps it out of URL', async () => {
    let capturedUrl = '';
    let capturedHeaders = {};

    global.fetch = vi.fn().mockImplementation((url, options) => {
      capturedUrl = url;
      capturedHeaders = options.headers;
      return Promise.resolve({
        ok: true,
        json: async () => mockAuthorizedTwinResponse,
      });
    });

    const secretToken = 'super-secret-session-token-xyz';

    render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken={secretToken}
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('twin-channels-grid')).toBeInTheDocument();
    });

    // Token must be in Authorization header
    expect(capturedHeaders['Authorization']).toBe(`Bearer ${secretToken}`);

    // Token must NOT be in URL
    expect(capturedUrl).not.toContain(secretToken);
    expect(capturedUrl).toBe('http://127.0.0.1:8000/v1/machines/machine-lathe-01/twin');
  });

  it('displays generic access error and clears previous machine data upon access denial', async () => {
    // 1. Initial success response
    global.fetch = vi.fn().mockResolvedValueOnce({
      ok: true,
      json: async () => mockAuthorizedTwinResponse,
    });

    const { rerender } = render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="valid-token"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('twin-channels-grid')).toBeInTheDocument();
      expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
    });

    // 2. Denied response (e.g. 404 Machine not found or access denied)
    global.fetch = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: async () => ({ error: 'Machine not found or access denied' }),
    });

    // Rerender with unauthorized token or foreign machine
    rerender(
      <TwinMonitor
        machineId="machine-foreign-02"
        sessionToken="unauthorized-token"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('twin-error')).toBeInTheDocument();
    });

    expect(screen.getByTestId('twin-error')).toHaveTextContent('Machine not found or access denied');

    // CRITICAL: Verify previous machine data is completely wiped out
    expect(screen.queryByTestId('twin-channels-grid')).not.toBeInTheDocument();
    expect(screen.queryByTestId('value-rpm')).not.toBeInTheDocument();
  });

  it('immediately hides prior readings while subsequent request is pending', async () => {
    let resolveSecondRequest;
    const secondPromise = new Promise((resolve) => {
      resolveSecondRequest = resolve;
    });

    global.fetch = vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockAuthorizedTwinResponse,
      })
      .mockImplementationOnce(() => secondPromise);

    const { rerender } = render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="token-admin"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    // Wait for first machine data to display
    await waitFor(() => {
      expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
    });

    // Switch machine
    rerender(
      <TwinMonitor
        machineId="machine-foreign-02"
        sessionToken="token-admin"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    // Immediately hide readings from prior selection!
    expect(screen.queryByTestId('twin-channels-grid')).not.toBeInTheDocument();
    expect(screen.queryByTestId('value-rpm')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toBeInTheDocument(); // Loading the new selection

    // Clean up second request
    await act(async () => {
      resolveSecondRequest({
        ok: false,
        status: 404,
        json: async () => ({ error: 'Machine not found or access denied' }),
      });
    });
  });

  it('deterministic regression: start authorized request, switch to denial, resolve old request last; denial stays visible and old readings never reappear', async () => {
    let resolveFirstRequest;
    const firstRequestPromise = new Promise((resolve) => {
      resolveFirstRequest = resolve;
    });

    let resolveSecondRequest;
    const secondRequestPromise = new Promise((resolve) => {
      resolveSecondRequest = resolve;
    });

    global.fetch = vi.fn().mockImplementation((url) => {
      if (url.includes('machine-lathe-01')) {
        return firstRequestPromise;
      }
      if (url.includes('machine-foreign-02')) {
        return secondRequestPromise;
      }
      return Promise.reject(new Error('Unknown URL'));
    });

    // 1. Start authorized request for machine-lathe-01
    const { rerender } = render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="token-admin"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    // Initial state: loading is visible, no twin state yet
    expect(screen.getByRole('status')).toBeInTheDocument();
    expect(screen.queryByTestId('twin-channels-grid')).not.toBeInTheDocument();

    // 2. Switch to machine-foreign-02 (returns denial) while first request is still in-flight
    rerender(
      <TwinMonitor
        machineId="machine-foreign-02"
        sessionToken="token-admin"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    // Verify readings from prior selection are immediately hidden (still none shown)
    expect(screen.queryByTestId('twin-channels-grid')).not.toBeInTheDocument();

    // 3. Resolve the second request first with denial
    await act(async () => {
      resolveSecondRequest({
        ok: false,
        status: 404,
        json: async () => ({ error: 'Machine not found or access denied' }),
      });
    });

    // Verify denial is visible
    await waitFor(() => {
      expect(screen.getByTestId('twin-error')).toBeInTheDocument();
      expect(screen.getByTestId('twin-error')).toHaveTextContent('Machine not found or access denied');
    });
    expect(screen.queryByTestId('twin-channels-grid')).not.toBeInTheDocument();

    // 4. Now resolve the OLD (superseded) authorized request LAST
    await act(async () => {
      resolveFirstRequest({
        ok: true,
        json: async () => mockAuthorizedTwinResponse,
      });
    });

    // 5. Verify the denial stays visible and the old readings NEVER reappear!
    expect(screen.getByTestId('twin-error')).toBeInTheDocument();
    expect(screen.getByTestId('twin-error')).toHaveTextContent('Machine not found or access denied');
    expect(screen.queryByTestId('twin-channels-grid')).not.toBeInTheDocument();
    expect(screen.queryByTestId('value-rpm')).not.toBeInTheDocument();
  });

  it('regression check: first committed render after changing machine contains no previous readings', async () => {
    let resolveSecondRequest;
    const secondRequestPromise = new Promise((resolve) => {
      resolveSecondRequest = resolve;
    });

    global.fetch = vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockAuthorizedTwinResponse,
      })
      .mockImplementationOnce(() => secondRequestPromise);

    const { rerender } = render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="token-admin-1"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    // Confirm initial machine readings are rendered
    await waitFor(() => {
      expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
      expect(screen.getByTestId('twin-channels-grid')).toBeInTheDocument();
    });

    // Change machine selection
    rerender(
      <TwinMonitor
        machineId="machine-standby-02"
        sessionToken="token-admin-1"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    // CRITICAL: On the very first committed render (before second request resolves),
    // no previous readings must be visible in the DOM
    expect(screen.queryByTestId('twin-channels-grid')).not.toBeInTheDocument();
    expect(screen.queryByTestId('value-rpm')).not.toBeInTheDocument();
    expect(screen.queryByTestId('channel-rpm')).not.toBeInTheDocument();
    expect(screen.getByText(/machine-standby-02/i)).toBeInTheDocument();

    // Clean up
    await act(async () => {
      resolveSecondRequest({
        ok: false,
        status: 404,
        json: async () => ({ error: 'Machine not found or access denied' }),
      });
    });
  });

  it('regression check: first committed render after changing session contains no previous readings', async () => {
    let resolveSecondRequest;
    const secondRequestPromise = new Promise((resolve) => {
      resolveSecondRequest = resolve;
    });

    global.fetch = vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => mockAuthorizedTwinResponse,
      })
      .mockImplementationOnce(() => secondRequestPromise);

    const { rerender } = render(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="token-admin-1"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    // Confirm initial machine readings are rendered
    await waitFor(() => {
      expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
      expect(screen.getByTestId('twin-channels-grid')).toBeInTheDocument();
    });

    // Change session selection for the same machine
    rerender(
      <TwinMonitor
        machineId="machine-lathe-01"
        sessionToken="token-user-2"
        apiBaseUrl="http://127.0.0.1:8000"
      />
    );

    // CRITICAL: On the very first committed render (before second request resolves),
    // no previous readings must be visible in the DOM
    expect(screen.queryByTestId('twin-channels-grid')).not.toBeInTheDocument();
    expect(screen.queryByTestId('value-rpm')).not.toBeInTheDocument();
    expect(screen.queryByTestId('channel-rpm')).not.toBeInTheDocument();

    // Clean up
    await act(async () => {
      resolveSecondRequest({
        ok: false,
        status: 404,
        json: async () => ({ error: 'Machine not found or access denied' }),
      });
    });
  });
});
