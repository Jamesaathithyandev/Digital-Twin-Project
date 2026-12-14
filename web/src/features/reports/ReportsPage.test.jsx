import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, cleanup } from '@testing-library/react';
import { ReportsPage } from './ReportsPage';

describe('ReportsPage verified maintenance report', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    global.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('loads investigation report JSON with citations, review, and intervention outcomes', async () => {
    global.fetch = vi.fn().mockImplementation(async (url) => {
      const s = String(url);
      if (s.includes('/investigations?')) {
        return { ok: true, json: async () => ({ investigations: [] }) };
      }
      if (s.endsWith('/investigations')) {
        return {
          ok: true,
          json: async () => ({
            investigations: [
              {
                job_id: 'job-rpt-1',
                status: 'reviewed_confirmed',
                original_finding: { leading_cause: 'overheating' },
              },
            ],
          }),
        };
      }
      if (s.includes('/v1/investigations/job-rpt-1/report')) {
        return {
          ok: true,
          json: async () => ({
            report_metadata: {
              job_id: 'job-rpt-1',
              source_provenance: 'simulated',
              generated_at: '2026-12-14T12:00:00Z',
            },
            machine: {
              machine_id: 'machine-pump-drive-01',
              display_name: 'Coolant Pump #1',
              factory_names: ['West Utilities Plant'],
            },
            finding: {
              leading_cause: 'overheating',
              uncertainty: 'moderate',
              uncertainty_reason: 'Cooling SOP matched.',
              recommendations: [
                { recommendation_id: 'rec-1', priority: 'scheduled', action: 'Flush bypass valve', purpose: 'Restore flow' },
              ],
              model_version: 'Qwen2.5-1.5B',
              stop_reason: 'resolved_on_initial_pass',
            },
            readings: [
              { evidence_id: 'ev-obs-1', observed_at: '2026-12-14T11:55:00Z', summary: 'temperature=81 C', provenance: 'simulated' },
            ],
            citations: [
              { evidence_id: 'ev-doc-1', source_type: 'document_passage', title: 'Cooling SOP', version: '1.0', locator: '§3.2', excerpt: 'Bleed bypass valve.' },
            ],
            timeline: [
              { timestamp: '2026-12-14T11:55:00Z', label: 'Evidence window opened', detail: '10 readings' },
            ],
            engineer_decision: {
              current_decision: 'confirmed',
              final_cause: 'overheating',
              reviews: [{ review_id: 'r1', decision: 'confirmed', reviewed_at: '2026-12-14T11:58:00Z', reviewer_user_id: 'eng-1', rationale: 'Verified.' }],
            },
            intervention_and_outcome: {
              outcomes: [{ outcome_id: 'o1', intervention_taken: 'Flushed exchanger', observed_result: 'Dropped to 64 C', resolved_fault: true, recorded_at: '2026-12-14T11:59:00Z' }],
            },
          }),
        };
      }
      return { ok: false, json: async () => ({}) };
    });

    render(
      <ReportsPage
        sessionToken="token-admin"
        selectedMachineId="machine-pump-drive-01"
        selectedJobId="job-rpt-1"
        machines={[{ machine_id: 'machine-pump-drive-01', display_name: 'Coolant Pump #1' }]}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('maintenance-report-sheet')).toBeInTheDocument();
    });
    expect(screen.getByTestId('report-decision-badge')).toHaveTextContent(/confirmed \(overheating\)/i);
    expect(screen.getByTestId('report-outcome-entry')).toHaveTextContent(/Flushed exchanger/i);
    expect(screen.getByTestId('btn-print-report')).not.toBeDisabled();
    expect(screen.getByTestId('btn-download-md')).not.toBeDisabled();
  });
});
