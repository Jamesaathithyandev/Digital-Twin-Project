import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, act, fireEvent } from '@testing-library/react';
import { MachineRegistry } from './MachineRegistry';

describe('MachineRegistry Component', () => {
  const mockMotorCorpMachines = [
    { machine_id: 'machine-lathe-01', display_name: 'MotorCorp CNC Lathe 01' },
    { machine_id: 'machine-new-standby', display_name: 'MotorCorp Standby Motor' },
  ];

  const mockForeignCorpMachines = [
    { machine_id: 'machine-foreign-02', display_name: 'ForeignCorp Milling Spindle' },
  ];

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
      <MachineRegistry
        sessionToken="token-admin-motorcorp"
        selectedMachineId={null}
        onSelectMachine={vi.fn()}
      />
    );

    expect(screen.getByRole('status')).toBeInTheDocument();
    expect(screen.getByText(/loading authorized machines/i)).toBeInTheDocument();

    await act(async () => {
      resolveFetch({
        ok: true,
        json: async () => ({ machines: mockMotorCorpMachines }),
      });
    });

    await waitFor(() => {
      expect(screen.getByText('MotorCorp CNC Lathe 01')).toBeInTheDocument();
    });
  });

  it('displays machine names and IDs in stable order when authorized', async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ machines: mockMotorCorpMachines }),
    });

    render(
      <MachineRegistry
        sessionToken="token-admin-motorcorp"
        selectedMachineId={null}
        onSelectMachine={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('MotorCorp CNC Lathe 01')).toBeInTheDocument();
      expect(screen.getByText('machine-lathe-01')).toBeInTheDocument();
      expect(screen.getByText('MotorCorp Standby Motor')).toBeInTheDocument();
      expect(screen.getByText('machine-new-standby')).toBeInTheDocument();
    });

    const items = screen.getAllByRole('listitem');
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent('MotorCorp CNC Lathe 01');
    expect(items[1]).toHaveTextContent('MotorCorp Standby Motor');
  });

  it('displays empty state when organization has no machines', async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ machines: [] }),
    });

    render(
      <MachineRegistry
        sessionToken="token-admin-empty"
        selectedMachineId={null}
        onSelectMachine={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('registry-empty')).toBeInTheDocument();
      expect(screen.getByText(/no machines registered for this organization/i)).toBeInTheDocument();
    });
  });

  it('displays generic access denied state when token is invalid', async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 401,
      json: async () => ({ error: 'Access denied' }),
    });

    render(
      <MachineRegistry
        sessionToken="invalid-token-xyz"
        selectedMachineId={null}
        onSelectMachine={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('registry-error')).toBeInTheDocument();
      expect(screen.getByText(/access denied/i)).toBeInTheDocument();
    });
  });

  it('invokes onSelectMachine when a machine card button is clicked', async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ machines: mockMotorCorpMachines }),
    });

    const handleSelect = vi.fn();

    render(
      <MachineRegistry
        sessionToken="token-admin-motorcorp"
        selectedMachineId="machine-lathe-01"
        onSelectMachine={handleSelect}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('MotorCorp Standby Motor')).toBeInTheDocument();
    });

    const standbyCard = screen.getByTestId('machine-card-machine-new-standby');
    fireEvent.click(standbyCard);

    expect(handleSelect).toHaveBeenCalledWith('machine-new-standby');
  });

  it('indicates the active selected twin with aria-pressed and badge', async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ machines: mockMotorCorpMachines }),
    });

    render(
      <MachineRegistry
        sessionToken="token-admin-motorcorp"
        selectedMachineId="machine-lathe-01"
        onSelectMachine={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('machine-card-machine-lathe-01')).toBeInTheDocument();
    });

    const latheCard = screen.getByTestId('machine-card-machine-lathe-01');
    const standbyCard = screen.getByTestId('machine-card-machine-new-standby');

    expect(latheCard).toHaveAttribute('aria-pressed', 'true');
    expect(standbyCard).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByText(/● active twin/i)).toBeInTheDocument();
  });

  it('immediately clears previous list on the first committed render when session changes', async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ machines: mockMotorCorpMachines }),
    });

    const { rerender } = render(
      <MachineRegistry
        sessionToken="token-admin-motorcorp"
        selectedMachineId={null}
        onSelectMachine={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('MotorCorp CNC Lathe 01')).toBeInTheDocument();
    });

    // Mock fetch for second session with a deferred resolution
    let resolveSecond;
    const secondFetchPromise = new Promise((resolve) => {
      resolveSecond = resolve;
    });
    global.fetch = vi.fn().mockImplementation(() => secondFetchPromise);

    // Switch session token to foreign corp
    rerender(
      <MachineRegistry
        sessionToken="token-admin-foreign"
        selectedMachineId={null}
        onSelectMachine={vi.fn()}
      />
    );

    // On the immediate committed render, MotorCorp machines must be synchronously gone
    expect(screen.queryByText('MotorCorp CNC Lathe 01')).toBeNull();
    expect(screen.queryByText('MotorCorp Standby Motor')).toBeNull();
    expect(screen.getByRole('status')).toBeInTheDocument();

    // Now resolve second session fetch
    await act(async () => {
      resolveSecond({
        ok: true,
        json: async () => ({ machines: mockForeignCorpMachines }),
      });
    });

    await waitFor(() => {
      expect(screen.getByText('ForeignCorp Milling Spindle')).toBeInTheDocument();
      expect(screen.getByText('machine-foreign-02')).toBeInTheDocument();
    });

    // MotorCorp machines must remain completely absent
    expect(screen.queryByText('MotorCorp CNC Lathe 01')).toBeNull();
  });

  it('ignores responses from superseded requests when session changes', async () => {
    let resolveFirst;
    let resolveSecond;

    const firstPromise = new Promise((resolve) => {
      resolveFirst = resolve;
    });
    const secondPromise = new Promise((resolve) => {
      resolveSecond = resolve;
    });

    let callCount = 0;
    global.fetch = vi.fn().mockImplementation(() => {
      callCount++;
      if (callCount === 1) return firstPromise;
      return secondPromise;
    });

    const { rerender } = render(
      <MachineRegistry
        sessionToken="token-admin-motorcorp"
        selectedMachineId={null}
        onSelectMachine={vi.fn()}
      />
    );

    // Switch to second session before first resolves
    rerender(
      <MachineRegistry
        sessionToken="token-admin-foreign"
        selectedMachineId={null}
        onSelectMachine={vi.fn()}
      />
    );

    // Resolve second session FIRST
    await act(async () => {
      resolveSecond({
        ok: true,
        json: async () => ({ machines: mockForeignCorpMachines }),
      });
    });

    await waitFor(() => {
      expect(screen.getByText('ForeignCorp Milling Spindle')).toBeInTheDocument();
    });

    // Now resolve delayed first session LAST
    await act(async () => {
      resolveFirst({
        ok: true,
        json: async () => ({ machines: mockMotorCorpMachines }),
      });
    });

    // Confirm that the delayed first session was ignored and ForeignCorp remains displayed
    expect(screen.getByText('ForeignCorp Milling Spindle')).toBeInTheDocument();
    expect(screen.queryByText('MotorCorp CNC Lathe 01')).toBeNull();
    expect(screen.queryByText('MotorCorp Standby Motor')).toBeNull();
  });
});
