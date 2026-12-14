import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, fireEvent, cleanup } from '@testing-library/react';
import { App } from './App';

function buildMockFetch({ deferredFactoryPromise = null } = {}) {
  return vi.fn().mockImplementation((url) => {
    const urlStr = String(url);
    if (urlStr.endsWith('/v1/factories')) {
      if (deferredFactoryPromise) return deferredFactoryPromise;
      return Promise.resolve({
        ok: true,
        json: async () => ({
          factories: [
            {
              factory_id: 'factory-machining-north',
              display_name: 'North Precision Machining Plant',
              plant_type: 'machining',
              description: 'Machining plant',
              floor_columns: 12,
              floor_rows: 8,
              equipment_count: 1,
              connected_twin_count: 1,
              zones: [{ zone_id: 'z-a', name: 'Zone A · Spindle Bay', zone_type: 'machining', grid_x: 0.6, grid_y: 0.8, width: 4.5, depth: 3.2 }],
            },
          ],
        }),
      });
    }
    if (urlStr.includes('/v1/factories/factory-machining-north')) {
      return Promise.resolve({
        ok: true,
        json: async () => ({
          factory: {
            factory_id: 'factory-machining-north',
            display_name: 'North Precision Machining Plant',
            plant_type: 'machining',
            description: 'Machining plant',
            floor_columns: 12,
            floor_rows: 8,
            zones: [{ zone_id: 'z-a', name: 'Zone A · Spindle Bay', zone_type: 'machining', grid_x: 0.6, grid_y: 0.8, width: 4.5, depth: 3.2 }],
          },
          equipment: [
            {
              equipment_id: 'eq-cnc-lathe-01',
              factory_id: 'factory-machining-north',
              display_name: 'CNC Lathe #1 (Spindle Twin)',
              equipment_type: 'cnc_lathe',
              zone_id: 'z-a',
              zone_label: 'Zone A · Spindle Bay',
              pos_x: 2.1,
              pos_y: 2.2,
              rotation_deg: 0,
              twin_machine_id: 'machine-lathe-01',
              twin_role_note: 'Spindle motor twin enclosure.',
              is_illustrative: false,
              supported_channels: ['rpm'],
            },
          ],
        }),
      });
    }
    if (urlStr.includes('/v1/machines/machine-lathe-01/twin')) {
      return Promise.resolve({
        ok: true,
        json: async () => ({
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
            },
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
          supported_channels: ['rpm'],
          channels: { rpm: [] },
        }),
      });
    }
    if (urlStr.includes('/v1/machines/machine-lathe-01/investigations')) {
      return Promise.resolve({ ok: true, json: async () => ({ investigations: [] }) });
    }
    if (urlStr.includes('/v1/machines')) {
      return Promise.resolve({
        ok: true,
        json: async () => ({
          machines: [{ machine_id: 'machine-lathe-01', display_name: 'Lathe Motor #1' }],
        }),
      });
    }
    if (urlStr.includes('/v1/local-cases') || urlStr.includes('/v1/publications')) {
      return Promise.resolve({ ok: true, json: async () => ({ local_cases: [], publications: [] }) });
    }
    return Promise.reject(new Error(`Unknown url: ${urlStr}`));
  });
}

describe('App Navigation & Session Controls', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    global.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('renders Factory Overview as primary screen with unified navigation and collapsible demo controls', async () => {
    global.fetch = buildMockFetch();
    render(<App />);

    // Primary nav tabs present, Factory Overview active, obsolete checkpoint subtitle removed
    expect(screen.getByTestId('nav-factory-overview')).toHaveAttribute('aria-current', 'page');
    expect(screen.getByTestId('nav-investigations')).toBeInTheDocument();
    expect(screen.getByTestId('nav-knowledge-exchange')).toBeInTheDocument();
    expect(screen.queryByText(/Checkpoint 03L/i)).toBeNull();
    expect(screen.queryByTestId('session-settings-panel')).toBeNull();

    await waitFor(
      () => {
        expect(screen.getByTestId('floor-factory-name')).toHaveTextContent('North Precision Machining Plant');
        expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
      },
      { timeout: 4000 }
    );

    // Navigate to Manuals, Investigations, and Knowledge Exchange seamlessly
    expect(screen.getByTestId('nav-manuals')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('nav-investigations'));
    await waitFor(() => {
      expect(screen.getByTestId('investigations-view')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('nav-knowledge-exchange'));
    await waitFor(() => {
      expect(screen.getByTestId('knowledge-exchange-view')).toBeInTheDocument();
    });
  });

  it('opens the demo session drawer and synchronously clears previous factory telemetry when switching organization session', async () => {
    global.fetch = buildMockFetch();
    render(<App />);

    await waitFor(
      () => {
        expect(screen.getByTestId('value-rpm')).toHaveTextContent('1750 RPM');
      },
      { timeout: 4000 }
    );

    // Open collapsible Demo & Session settings panel
    fireEvent.click(screen.getByTestId('btn-toggle-session-panel'));
    expect(screen.getByTestId('session-settings-panel')).toBeInTheDocument();

    let resolveSecondFactories;
    const secondPromise = new Promise((resolve) => {
      resolveSecondFactories = resolve;
    });
    global.fetch = buildMockFetch({ deferredFactoryPromise: secondPromise });

    fireEvent.click(screen.getByTestId('preset-foreign'));

    // Synchronously cleared before new response arrives
    expect(screen.queryByTestId('value-rpm')).toBeNull();
    expect(screen.queryByTestId('floor-factory-name')).toBeNull();

    // Resolve pending request cleanly inside assertions so no post-test act() warning remains
    resolveSecondFactories({ ok: true, json: async () => ({ factories: [] }) });
    await waitFor(() => {
      expect(screen.getByTestId('factory-overview-empty')).toBeInTheDocument();
    });
  });

  it('hands off the second reviewed case directly from Investigations into KnowledgeSharing', async () => {
    const previewPayloads = [];
    const publishCalls = [];
    global.fetch = vi.fn().mockImplementation(async (url, opts = {}) => {
      const u = String(url);
      if (u.endsWith('/v1/factories')) {
        return { ok: true, json: async () => ({ factories: [] }) };
      }
      if (u.includes('/v1/machines/machine-lathe-01/investigations')) {
        return {
          ok: true,
          json: async () => ({
            investigations: [
              {
                job_id: 'job-case-1',
                status: 'reviewed_confirmed',
                context: { channel: 'temperature', run_scope: 'sim-1', observations_count: 10 },
                original_finding: { leading_cause: 'overheating', overall_uncertainty: 'moderate', hypotheses: [], recommendations: [], evidence_ledger: [], limitations: [] },
                human_review: { current_decision: 'confirmed', final_cause: 'overheating', reviews: [{ review_id: 'r1', decision: 'confirmed', final_cause: 'overheating', reviewer_user_id: 'admin-01', rationale: 'Case 1' }], outcomes: [], validated_local_case_id: 'lcase-job-1', validated_local_case_version: '1.0' },
              },
              {
                job_id: 'job-case-2',
                status: 'reviewed_confirmed',
                context: { channel: 'vibration', run_scope: 'sim-2', observations_count: 10 },
                original_finding: { leading_cause: 'mechanical_overload', overall_uncertainty: 'moderate', hypotheses: [], recommendations: [], evidence_ledger: [], limitations: [] },
                human_review: { current_decision: 'confirmed', final_cause: 'mechanical_overload', reviews: [{ review_id: 'r2', decision: 'confirmed', final_cause: 'mechanical_overload', reviewer_user_id: 'admin-01', rationale: 'Case 2' }], outcomes: [], validated_local_case_id: 'lcase-job-2', validated_local_case_version: '2.0' },
              },
            ],
          }),
        };
      }
      if (u.includes('/v1/machines')) {
        return { ok: true, json: async () => ({ machines: [{ machine_id: 'machine-lathe-01', display_name: 'Lathe Motor #1' }] }) };
      }
      if (u.includes('/v1/local-cases')) {
        return {
          ok: true,
          json: async () => ({
            local_cases: [
              { case_id: 'lcase-job-1', version: '1.0', confirmed_cause: 'overheating' },
              { case_id: 'lcase-job-2', version: '2.0', confirmed_cause: 'mechanical_overload' },
            ],
          }),
        };
      }
      if (u.includes('/v1/publications')) {
        return { ok: true, json: async () => ({ publications: [] }) };
      }
      if (u.includes('/publication-previews')) {
        previewPayloads.push({ url: u, body: JSON.parse(opts.body) });
        return {
          ok: true,
          status: 201,
          json: async () => ({
            preview: {
              preview_id: 'prev-2',
              source_case_id: 'lcase-job-2',
              source_case_version: '2.0',
              preview_digest: 'dig-2',
              excluded_fields: ['excluded:tenant_id(org_motor_corp)'],
              payload: { confirmed_cause: 'mechanical_overload', operating_regime: 'nominal', fault_signature: 'Overload signature' },
            },
          }),
        };
      }
      if (u.includes('/cases/lcase-job-2/publications')) {
        publishCalls.push({ url: u, body: JSON.parse(opts.body) });
        return { ok: true, status: 201, json: async () => ({ publication: { case_id: 'sc-lcase-job-2', version: '1.0', status: 'published' } }) };
      }
      return { ok: false, json: async () => ({}) };
    });

    render(<App />);
    fireEvent.click(screen.getByTestId('nav-investigations'));
    await waitFor(() => {
      expect(screen.getByTestId('ir-job-tab-job-case-2')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('ir-job-tab-job-case-2'));
    fireEvent.click(screen.getByRole('button', { name: 'Engineer review' }));
    await waitFor(() => {
      expect(screen.getByTestId('ir-open-sharing-btn')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('ir-open-sharing-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('knowledge-sharing')).toBeInTheDocument();
    });
    expect(screen.getByLabelText('Reviewed case').value).toContain('lcase-job-2');

    fireEvent.click(screen.getByTestId('ks-preview-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('ks-preview-box')).toHaveTextContent('mechanical_overload');
    });
    expect(previewPayloads[0].url).toContain('/cases/lcase-job-2/publication-previews');
    expect(previewPayloads[0].body.version).toBe('2.0');

    fireEvent.click(screen.getByTestId('ks-publish-btn'));
    await waitFor(() => {
      expect(publishCalls.length).toBe(1);
    });
  });

  it('carries selected machine and job context cleanly into Assistant and Reports views', async () => {
    global.fetch = vi.fn().mockImplementation(async (url) => {
      const u = String(url);
      if (u.endsWith('/v1/factories')) {
        return { ok: true, json: async () => ({ factories: [] }) };
      }
      if (u.includes('/v1/machines/machine-lathe-01/investigations')) {
        return {
          ok: true,
          json: async () => ({
            investigations: [
              {
                job_id: 'job-carried-1',
                status: 'reviewed_confirmed',
                context: { channel: 'temperature', run_scope: 'sim-1', observations_count: 10 },
                original_finding: { leading_cause: 'overheating', uncertainty: 'moderate', hypotheses: [], recommendations: [], evidence_ledger: [], limitations: [] },
                human_review: { current_decision: 'confirmed', final_cause: 'overheating', reviews: [], outcomes: [] },
              },
            ],
          }),
        };
      }
      if (u.includes('/v1/investigations/job-carried-1/report')) {
        return {
          ok: true,
          json: async () => ({
            report_metadata: { job_id: 'job-carried-1', source_provenance: 'simulated', generated_at: '2026-12-14T12:00:00Z' },
            machine: { machine_id: 'machine-lathe-01', display_name: 'Lathe Motor #1', factory_names: ['North Plant'] },
            finding: { leading_cause: 'overheating', uncertainty: 'moderate', uncertainty_reason: 'Cooling SOP.', recommendations: [] },
            readings: [],
            citations: [],
            timeline: [],
            engineer_decision: { current_decision: 'confirmed', final_cause: 'overheating', reviews: [] },
            intervention_and_outcome: { outcomes: [{ outcome_id: 'o-1', intervention_taken: 'Cleared shroud', observed_result: 'Normal 64 C', resolved_fault: true, recorded_at: '2026-12-14T12:00:00Z' }] },
          }),
        };
      }
      if (u.includes('/v1/machines')) {
        return { ok: true, json: async () => ({ machines: [{ machine_id: 'machine-lathe-01', display_name: 'Lathe Motor #1' }] }) };
      }
      return { ok: true, json: async () => ({}) };
    });

    render(<App />);
    fireEvent.click(screen.getByTestId('nav-investigations'));
    await waitFor(() => {
      expect(screen.getByTestId('ir-open-report-btn')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByTestId('ir-open-report-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('maintenance-report-sheet')).toBeInTheDocument();
    });
    expect(screen.getByTestId('report-outcome-entry')).toHaveTextContent(/Cleared shroud/i);

    fireEvent.click(screen.getByTestId('nav-assistant'));
    await waitFor(() => {
      expect(screen.getByTestId('assistant-page')).toBeInTheDocument();
      expect(screen.getByTestId('assistant-machine-select').value).toBe('machine-lathe-01');
    });
  });
});
