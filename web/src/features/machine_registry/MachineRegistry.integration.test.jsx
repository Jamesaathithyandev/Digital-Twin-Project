import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MachineRegistry } from './MachineRegistry';

const LIVE_BACKEND_URL = process.env.CDT_TEST_API_URL || 'http://127.0.0.1:18090';

describe('MachineRegistry live integration tests against running backend server', () => {
  it('loads authorized machines list for MotorCorp admin from live backend', async () => {
    render(
      <MachineRegistry
        sessionToken="token-admin-motorcorp"
        selectedMachineId={null}
        onSelectMachine={() => {}}
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    // Wait for live data from backend
    await waitFor(() => {
      expect(screen.getByTestId('machine-card-machine-lathe-01')).toBeInTheDocument();
    });

    expect(screen.getByText('Lathe Motor #1')).toBeInTheDocument();
    expect(screen.getByText('machine-lathe-01')).toBeInTheDocument();
    expect(screen.getByText('Standby Motor #2')).toBeInTheDocument();
    expect(screen.getByText('machine-new-standby')).toBeInTheDocument();

    // Verify foreign machine is NOT in MotorCorp's list
    expect(screen.queryByText('Press Motor #2')).toBeNull();
    expect(screen.queryByText('machine-foreign-02')).toBeNull();
  });

  it('loads authorized machines list for ForeignCorp admin from live backend without MotorCorp machines', async () => {
    render(
      <MachineRegistry
        sessionToken="token-admin-foreign"
        selectedMachineId={null}
        onSelectMachine={() => {}}
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('machine-card-machine-foreign-02')).toBeInTheDocument();
    });

    expect(screen.getByText('Press Motor #2')).toBeInTheDocument();
    expect(screen.getByText('machine-foreign-02')).toBeInTheDocument();

    // Verify MotorCorp machines are NOT present
    expect(screen.queryByText('Lathe Motor #1')).toBeNull();
    expect(screen.queryByText('machine-lathe-01')).toBeNull();
  });

  it('displays empty state for tenant with zero registered machines', async () => {
    render(
      <MachineRegistry
        sessionToken="token-admin-empty"
        selectedMachineId={null}
        onSelectMachine={() => {}}
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('registry-empty')).toBeInTheDocument();
      expect(screen.getByText(/no machines registered for this organization/i)).toBeInTheDocument();
    });
  });

  it('displays generic access denied state for invalid session token', async () => {
    render(
      <MachineRegistry
        sessionToken="invalid-token-xyz"
        selectedMachineId={null}
        onSelectMachine={() => {}}
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('registry-error')).toBeInTheDocument();
      expect(screen.getByText(/access denied/i)).toBeInTheDocument();
    });
  });

  it('immediately clears previous organization list when session token switches', async () => {
    const { rerender } = render(
      <MachineRegistry
        sessionToken="token-admin-motorcorp"
        selectedMachineId={null}
        onSelectMachine={() => {}}
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('Lathe Motor #1')).toBeInTheDocument();
    });

    // Switch session to ForeignCorp
    rerender(
      <MachineRegistry
        sessionToken="token-admin-foreign"
        selectedMachineId={null}
        onSelectMachine={() => {}}
        apiBaseUrl={LIVE_BACKEND_URL}
      />
    );

    // MotorCorp machines must be gone immediately
    expect(screen.queryByText('Lathe Motor #1')).toBeNull();

    // Wait for ForeignCorp machines to load
    await waitFor(() => {
      expect(screen.getByText('Press Motor #2')).toBeInTheDocument();
    });

    expect(screen.queryByText('Lathe Motor #1')).toBeNull();
  });
});
