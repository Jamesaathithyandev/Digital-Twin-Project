import React from 'react';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SimulationDemo } from './SimulationDemo';

describe('College simulation walkthrough', () => {
  const originalFetch = global.fetch;

  afterEach(() => {
    cleanup();
    global.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('explains a temperature alert only once the measured threshold is crossed', () => {
    render(<SimulationDemo sessionToken="" />);
    expect(screen.getByTestId('demo-temperature-rule')).toHaveTextContent('No alert');
    fireEvent.change(screen.getByLabelText('Timeline'), { target: { value: '23' } });
    expect(screen.getByTestId('demo-temperature-rule')).toHaveTextContent(/Alert: .* is above 75 °C/);
  });

  it('distinguishes a missing sensor reading from a measured zero', () => {
    render(<SimulationDemo sessionToken="" />);
    const scenario = screen.getByLabelText('Scenario');
    fireEvent.change(scenario, { target: { value: 'dropout' } });
    fireEvent.change(screen.getByLabelText('Timeline'), { target: { value: '11' } });
    expect(screen.getByTestId('demo-reading-1')).toHaveTextContent('No reading');
    expect(screen.getByTestId('demo-temperature-rule')).toHaveTextContent('The check cannot run.');
    fireEvent.change(scenario, { target: { value: 'stall' } });
    fireEvent.change(screen.getByLabelText('Timeline'), { target: { value: '23' } });
    expect(screen.getByTestId('demo-reading-0')).toHaveTextContent('0 RPM');
  });

  it('connects to machine scenario availability, displays all 5 inspectable roles, opens citation, and jumps to exact job', async () => {
    const onOpenInvestigations = vi.fn();
    global.fetch = vi.fn(async (url, opts = {}) => {
      const u = String(url);
      if (u.endsWith('/v1/factories')) {
        return {
          ok: true,
          json: async () => ({
            factories: [{ factory_id: 'fac-west', display_name: 'West Utilities' }],
          }),
        };
      }
      if (u.includes('/v1/factories/fac-west')) {
        return {
          ok: true,
          json: async () => ({
            equipment: [
              {
                equipment_id: 'eq-pump-drive-01',
                display_name: 'Coolant Pump Drive #1',
                twin_machine_id: 'machine-pump-drive-01',
                equipment_type: 'pump',
              },
            ],
          }),
        };
      }
      if (u.includes('/v1/machines/machine-pump-drive-01/scenarios')) {
        return {
          ok: true,
          json: async () => ({
            machine_id: 'machine-pump-drive-01',
            display_name: 'Coolant Pump Drive #1',
            source_id: 'sensor-pump-01',
            permitted_channels: ['rpm', 'temperature', 'vibration'],
            scenarios: [
              { id: 'heat', label: 'Overheating fault', fault_code: 'FLT-001', supported: true, unavailable_reason: null, summary: 'Thermal rise' },
              {
                id: 'load',
                label: 'Mechanical overload',
                fault_code: 'FLT-002',
                supported: false,
                unavailable_reason: 'Unavailable on this asset: requires current channel.',
                summary: 'Overload',
              },
            ],
          }),
        };
      }
      if (u.includes('/v1/machines/machine-pump-drive-01/simulations') && opts.method === 'POST') {
        return {
          ok: true,
          json: async () => ({
            run_id: 'run-pump-77',
            run_scope: 'sim-run-pump-77',
            job_id: 'job-pump-77',
            job_status: 'awaiting_review',
            machine: {
              machine_id: 'machine-pump-drive-01',
              display_name: 'Coolant Pump Drive #1',
              permitted_channels: ['rpm', 'temperature', 'vibration'],
            },
            samples: 2,
            coverage: 1.0,
            readings: [
              { event_id: 'e0', channel: 'temperature', value: 66.5, unit: '°C', observed_at: '2026-12-14T10:00:00Z' },
              { event_id: 'e1', channel: 'temperature', value: 82.0, unit: '°C', observed_at: '2026-12-14T10:00:05Z' },
              { event_id: 'e2', channel: 'rpm', value: 2920.0, unit: 'RPM', observed_at: '2026-12-14T10:00:05Z' },
            ],
            ledger: { temperature: '10/10 samples', manual_1: 'Check glycol strainer.' },
            model: 'Qwen2.5-1.5B-Instruct · Q4_K_M',
            model_available: true,
            roles: {
              monitoring: { status: 'completed', total_samples: 72, window_coverage: 1.0, unavailable_channels: ['current'], channels: { temperature: { sample_count: 10, expected_samples: 10, initial_median: 66.5, window_median: 82.0, unit: '°C' } } },
              anomaly_detection: { status: 'completed', threshold_status: 'alert', flagged_signals: ['temperature_above_threshold'], summary: 'Alert > 75 C' },
              retrieval: {
                status: 'completed',
                scope_note: 'Searched ONLY approved manuals for Coolant Pump Drive #1.',
                passages: [
                  {
                    evidence_id: 'doc:rev-pump-1:pas-1',
                    document_title: 'Glycol Pump SOP',
                    document_revision: '1.0',
                    section_locator: 'Page 1 · §6.4',
                    text: 'Check glycol suction strainer when housing exceeds 75 C.',
                  },
                ],
              },
              diagnosis: {
                status: 'completed',
                model: 'Qwen2.5-1.5B-Instruct · Q4_K_M',
                selected_choice: 'Possible overheating',
                cited_evidence: 'manual_1',
                citation: { evidence_id: 'doc:rev-pump-1:pas-1', document_title: 'Glycol Pump SOP', document_revision: '1.0', section_locator: 'Page 1 · §6.4', text: 'Check glycol suction strainer.' },
                uncertainty: 'moderate',
                uncertainty_reason: 'Supported by thermal signal and SOP.',
                hypotheses: [{ hypothesis_id: 'hyp-1', rank: 1, suspected_cause: 'overheating', uncertainty: 'moderate', rationale: 'Thermal rise' }],
                missing_notes: ["Channel 'current' is not equipped on this machine."],
              },
              recommendation: {
                status: 'completed',
                selected_choice: 'Review cooling and load records',
                purpose: 'Compare thermal curve before clearing.',
                cited_evidence: 'manual_1',
                citation: { evidence_id: 'doc:rev-pump-1:pas-1' },
              },
            },
          }),
        };
      }
      if (u.includes('/v1/evidence/doc%3Arev-pump-1%3Apas-1')) {
        return {
          ok: true,
          json: async () => ({
            evidence_id: 'doc:rev-pump-1:pas-1',
            status: 'accessible',
            title: 'Glycol Pump SOP',
            version: '1.0',
            locator: 'Page 1 · §6.4',
            content: 'Check glycol suction strainer when housing exceeds 75 C.',
          }),
        };
      }
      return { ok: false, json: async () => ({}) };
    });

    render(
      <SimulationDemo
        sessionToken="token-admin-motorcorp"
        selectedMachineId="machine-pump-drive-01"
        onOpenInvestigations={onOpenInvestigations}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('sim-unavailable-scenarios-note')).toHaveTextContent('requires current channel');
      expect(screen.getByTestId('demo-reading-3')).toHaveTextContent('Not connected');
    });

    fireEvent.click(screen.getByTestId('btn-run-simulation'));
    await waitFor(() => {
      expect(screen.getByTestId('sim-run-id')).toHaveTextContent('run-pump-77');
      expect(screen.getByTestId('sim-job-id')).toHaveTextContent('job-pump-77');
      expect(screen.getByTestId('sim-what-changed')).toHaveTextContent('Temperature +15.5 °C');
      expect(screen.getByTestId('sim-signal-pressure')).toHaveTextContent('Not connected');
    });

    // Inspect all 5 roles
    fireEvent.click(screen.getByTestId('role-tab-anomaly_detection'));
    expect(screen.getByTestId('role-panel-anomaly_detection')).toHaveTextContent('alert');

    fireEvent.click(screen.getByTestId('role-tab-retrieval'));
    expect(screen.getByTestId('retrieved-passage-0')).toHaveTextContent('Glycol Pump SOP');
    fireEvent.click(screen.getByTestId('btn-cite-passage-0'));
    await waitFor(() => {
      expect(screen.getByTestId('sim-citation-drawer')).toHaveTextContent('Revision 1.0');
      expect(screen.getByTestId('sim-citation-drawer')).toHaveTextContent('glycol suction strainer');
    });

    fireEvent.click(screen.getByTestId('role-tab-diagnosis'));
    expect(screen.getByTestId('diag-choice')).toHaveTextContent('Possible overheating');

    fireEvent.click(screen.getByTestId('role-tab-recommendation'));
    expect(screen.getByTestId('rec-choice')).toHaveTextContent('Review cooling and load records');

    // Jump straight to exact job ID
    fireEvent.click(screen.getByTestId('btn-open-this-investigation'));
    expect(onOpenInvestigations).toHaveBeenCalledWith('job-pump-77', 'machine-pump-drive-01');
  });

  it('clears previous run charts, diagnosis, citations, and job link when switching scenario and ignores stale delayed responses', async () => {
    let resolveDelayedHeat;
    let heatCallCount = 0;
    global.fetch = vi.fn(async (url, opts = {}) => {
      const u = String(url);
      if (u.endsWith('/v1/factories')) {
        return { ok: true, json: async () => ({ factories: [{ factory_id: 'fac-west', display_name: 'West Utilities' }] }) };
      }
      if (u.includes('/v1/factories/fac-west')) {
        return {
          ok: true,
          json: async () => ({
            equipment: [{ equipment_id: 'eq-pump-drive-01', display_name: 'Coolant Pump Drive #1', twin_machine_id: 'machine-pump-drive-01', equipment_type: 'pump' }],
          }),
        };
      }
      if (u.includes('/v1/machines/machine-pump-drive-01/scenarios')) {
        return {
          ok: true,
          json: async () => ({
            machine_id: 'machine-pump-drive-01',
            display_name: 'Coolant Pump Drive #1',
            source_id: 'sensor-pump-01',
            permitted_channels: ['rpm', 'temperature', 'vibration'],
            scenarios: [
              { id: 'heat', label: 'Overheating fault', fault_code: 'FLT-001', supported: true, unavailable_reason: null, summary: 'Thermal rise' },
              { id: 'bearing', label: 'Bearing degradation', fault_code: 'FLT-004', supported: true, unavailable_reason: null, summary: 'Bearing vibration rise' },
            ],
          }),
        };
      }
      if (u.includes('/v1/machines/machine-pump-drive-01/simulations') && opts.method === 'POST') {
        heatCallCount += 1;
        if (heatCallCount === 1) {
          return {
            ok: true,
            json: async () => ({
              run_id: 'run-heat-first',
              run_scope: 'sim-run-heat-first',
              job_id: 'job-heat-first',
              job_status: 'awaiting_review',
              scenario: { id: 'heat', label: 'Overheating fault' },
              machine: { machine_id: 'machine-pump-drive-01', display_name: 'Coolant Pump Drive #1', permitted_channels: ['rpm', 'temperature', 'vibration'] },
              samples: 2,
              coverage: 1.0,
              readings: [
                { event_id: 'e1', channel: 'temperature', value: 87.5, unit: '°C', observed_at: '2026-12-14T10:00:00Z' },
              ],
              ledger: { temperature: '10/10 samples' },
              model: 'Qwen2.5-1.5B-Instruct · Q4_K_M',
              model_available: true,
              roles: {
                monitoring: { status: 'completed', total_samples: 24, window_coverage: 1.0, unavailable_channels: ['current'], channels: {} },
                anomaly_detection: { status: 'completed', threshold_status: 'alert', flagged_signals: ['temperature_above_threshold'], summary: 'Alert' },
                retrieval: { status: 'completed', scope_note: 'Scoped', passages: [{ evidence_id: 'doc:rev-1:pas-1', document_title: 'SOP', document_revision: '1.0', section_locator: '§1', text: 'Overheat SOP' }] },
                diagnosis: { status: 'completed', model: 'Qwen2.5-1.5B-Instruct · Q4_K_M', selected_choice: 'Possible overheating', cited_evidence: 'manual_1', uncertainty: 'moderate', uncertainty_reason: 'High temp', hypotheses: [] },
                recommendation: { status: 'completed', selected_choice: 'Review cooling', purpose: 'Cooling check', cited_evidence: 'manual_1' },
              },
            }),
          };
        }
        return new Promise((resolve) => {
          resolveDelayedHeat = () =>
            resolve({
              ok: true,
              json: async () => ({
                run_id: 'run-heat-delayed',
                run_scope: 'sim-run-heat-delayed',
                job_id: 'job-heat-delayed',
                job_status: 'awaiting_review',
                scenario: { id: 'heat', label: 'Overheating fault' },
                machine: { machine_id: 'machine-pump-drive-01', display_name: 'Coolant Pump Drive #1', permitted_channels: ['rpm', 'temperature', 'vibration'] },
                samples: 1,
                coverage: 1.0,
                readings: [{ event_id: 'e2', channel: 'temperature', value: 89.1, unit: '°C', observed_at: '2026-12-14T10:01:00Z' }],
                ledger: {},
                model: 'Qwen2.5-1.5B-Instruct · Q4_K_M',
                model_available: true,
                roles: {
                  monitoring: { status: 'completed', total_samples: 24, window_coverage: 1.0, channels: {} },
                  anomaly_detection: { status: 'completed', threshold_status: 'alert', flagged_signals: [] },
                  retrieval: { status: 'empty', scope_note: 'Scoped', passages: [] },
                  diagnosis: { status: 'completed', selected_choice: 'Possible overheating', cited_evidence: 'temperature' },
                  recommendation: { status: 'completed', selected_choice: 'Review cooling', cited_evidence: 'temperature' },
                },
              }),
            });
        });
      }
      return { ok: false, json: async () => ({}) };
    });

    render(
      <SimulationDemo
        sessionToken="token-admin-motorcorp"
        selectedMachineId="machine-pump-drive-01"
        onOpenInvestigations={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('sim-machine-select')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('btn-run-simulation'));
    await waitFor(() => {
      expect(screen.getByTestId('sim-job-id')).toHaveTextContent('job-heat-first');
    });

    // Switch scenario to bearing without starting another run: previous run result MUST clear immediately
    fireEvent.change(screen.getByTestId('sim-scenario-select'), { target: { value: 'bearing' } });
    expect(screen.queryByTestId('sim-job-id')).toBeNull();
    expect(screen.queryByTestId('btn-open-this-investigation')).toBeNull();
    expect(screen.queryByTestId('btn-summary-open-investigation')).toBeNull();
    expect(screen.getByTestId('workbench-idle-state')).toHaveTextContent('Run this scenario to see results');

    // Switch back to heat, trigger delayed run, then immediately switch to bearing BEFORE it resolves
    fireEvent.change(screen.getByTestId('sim-scenario-select'), { target: { value: 'heat' } });
    fireEvent.click(screen.getByTestId('btn-run-simulation'));
    await waitFor(() => {
      expect(typeof resolveDelayedHeat).toBe('function');
    });
    fireEvent.change(screen.getByTestId('sim-scenario-select'), { target: { value: 'bearing' } });

    // Resolve delayed heat response after switching away
    resolveDelayedHeat();
    await new Promise((r) => setTimeout(r, 25));

    // Bearing must NOT display the abandoned delayed heat result
    expect(screen.queryByTestId('sim-job-id')).toBeNull();
    expect(screen.queryByTestId('btn-open-this-investigation')).toBeNull();
    expect(screen.getByTestId('workbench-idle-state')).toHaveTextContent('Run this scenario to see results');
  });
});
