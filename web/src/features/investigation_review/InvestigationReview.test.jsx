import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { InvestigationReview } from './InvestigationReview';

function makeExplanation(overrides = {}) {
  return {
    job_id: 'job-001',
    tenant_id: 'org-a',
    machine_id: 'motor-01',
    status: 'awaiting_review',
    variant: 'C',
    created_at: '2026-12-13T14:00:00Z',
    updated_at: '2026-12-13T14:00:05Z',
    usable_result_id: 'res-001',
    last_error: null,
    context: {
      run_scope: 'live',
      channel: 'temperature',
      start_time: '2026-12-13T13:59:00Z',
      end_time: '2026-12-13T13:59:10Z',
      cutoff_time: '2026-12-13T13:59:10Z',
      source_provenance: 'simulated',
      profile_version: '1.0.0',
      configuration_version: '1.0.0',
      baseline_id: 'BASE-01',
      baseline_version: '1.0.0',
      observations_count: 9,
      event_ids: ['e1', 'e2'],
    },
    attempts: [],
    original_finding: {
      diagnosis_id: 'diag-001',
      status: 'generated',
      leading_cause: 'overheating',
      uncertainty: 'medium',
      uncertainty_reason: 'Corroborated by sustained housing thermal excursion.',
      model_version: 'deterministic-system-c-v1',
      prompt_version: 'system-c-v1',
      model_is_substitute: true,
      created_at: '2026-12-13T14:00:05Z',
      hypotheses: [
        {
          hypothesis_id: 'hyp-1',
          suspected_cause: 'overheating',
          support_score: 0.78,
          rationale: 'Sustained temperature excursion above baseline.',
          supporting_evidence_ids: ['obs:motor-01:live:e1', 'doc:rev-1:pas-1'],
          missing_measurements: ['bearing_spectral_feature'],
          citation_validation_status: 'verified',
        },
      ],
      recommendations: [
        {
          recommendation_id: 'rec-1',
          action_summary: 'Inspect cooling fan louvers and verify airflow.',
          safety_class: 'advisory_inspection',
          requires_human_approval: true,
          supporting_evidence_ids: ['doc:rev-1:pas-1'],
          citation_validation_status: 'verified',
        },
      ],
      evidence_ledger: [],
      limitations: ['Generated using deterministic software substitute.'],
      citation_audit: {
        total_cited: 2,
        valid_cited: 2,
        invalid_refs: [],
        downgraded_claims: [],
      },
    },
    external_case_assessment: {
      mode: 'local_only',
      pool_id: null,
      admitted_count: 0,
      withheld_count: 0,
      decisions: [],
      fallback_reason: 'Variant C uses local evidence only.',
    },
    human_review: {
      current_decision: 'pending_review',
      final_cause: null,
      reviews: [],
      outcomes: [],
      validated_local_case_id: null,
      validated_local_case_version: null,
    },
    ...overrides,
  };
}

describe('InvestigationReview Unit Tests', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    global.fetch = originalFetch;
  });

  it('renders System C findings, uncertainty, missing signals, and resolves citations on click', async () => {
    const job = makeExplanation();
    global.fetch = vi.fn().mockImplementation((url) => {
      const s = String(url);
      if (s.includes('/v1/machines/motor-01/investigations')) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ machine_id: 'motor-01', investigations: [job] }),
        });
      }
      if (s.includes('/v1/evidence/doc%3Arev-1%3Apas-1')) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            evidence_id: 'doc:rev-1:pas-1',
            status: 'verified',
            source_type: 'document_passage',
            title: 'Motor Cooling Manual v1.0',
            content: 'Check inlet louvers for dust obstruction.',
            limitation: null,
          }),
        });
      }
      return Promise.reject(new Error(`Unexpected URL ${s}`));
    });

    render(<InvestigationReview machineId="motor-01" sessionToken="tok-eng" />);

    await waitFor(() => {
      expect(screen.getByTestId('ir-leading-cause')).toHaveTextContent('overheating');
    });
    expect(screen.getByTestId('ir-uncertainty')).toHaveTextContent('Uncertainty: medium');
    expect(screen.getByTestId('ir-missing-measurements')).toHaveTextContent('bearing_spectral_feature');
    expect(screen.getByTestId('ir-external-assessment')).toHaveTextContent('Variant C uses local evidence only');

    fireEvent.click(screen.getByTestId('ir-cite-doc:rev-1:pas-1'));
    await waitFor(() => {
      expect(screen.getByTestId('ir-citation-inspector')).toHaveTextContent(
        'Check inlet louvers for dust obstruction.'
      );
    });
  });

  it('synchronously clears prior tenant findings when machine or session changes', async () => {
    const job = makeExplanation();
    let resolveSecond;
    const secondPromise = new Promise((r) => {
      resolveSecond = r;
    });

    let callCount = 0;
    global.fetch = vi.fn().mockImplementation(() => {
      callCount += 1;
      if (callCount === 1) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ machine_id: 'motor-01', investigations: [job] }),
        });
      }
      return secondPromise;
    });

    const { rerender } = render(
      <InvestigationReview machineId="motor-01" sessionToken="tok-a" />
    );

    await waitFor(() => {
      expect(screen.getByTestId('ir-leading-cause')).toHaveTextContent('overheating');
    });

    rerender(<InvestigationReview machineId="motor-02" sessionToken="tok-b" />);
    expect(screen.queryByTestId('ir-leading-cause')).toBeNull();
    expect(screen.getByTestId('ir-loading')).toBeInTheDocument();

    resolveSecond({
      ok: false,
      json: async () => ({ error: 'Machine not found or access denied' }),
    });
    await waitFor(() => {
      expect(screen.getByTestId('ir-error')).toHaveTextContent('Machine not found or access denied');
    });
  });

  it('validates review inputs before posting and preserves original AI finding on RBAC error', async () => {
    const job = makeExplanation();
    global.fetch = vi.fn().mockImplementation((url, init) => {
      const s = String(url);
      if (s.includes('/investigations/job-001/reviews') && init?.method === 'POST') {
        return Promise.resolve({
          ok: false,
          status: 403,
          json: async () => ({ error: 'Engineer review permission denied' }),
        });
      }
      return Promise.resolve({
        ok: true,
        json: async () => ({ machine_id: 'motor-01', investigations: [job] }),
      });
    });

    render(<InvestigationReview machineId="motor-01" sessionToken="tok-viewer" />);

    await waitFor(() => {
      expect(screen.getByTestId('ir-leading-cause')).toHaveTextContent('overheating');
    });

    // Empty rationale validation
    fireEvent.click(screen.getByTestId('ir-submit-review-btn'));
    expect(screen.getByTestId('ir-review-feedback')).toHaveTextContent('Review rationale is required.');

    // Corrected mode missing corrected_cause
    fireEvent.click(screen.getByRole('button', {name: 'Engineer review'}));
    fireEvent.click(screen.getByLabelText('Correct root cause'));
    fireEvent.change(screen.getByLabelText(/Engineering Rationale/i), {
      target: { value: 'Motor shaft drag checked.' },
    });
    fireEvent.click(screen.getByTestId('ir-submit-review-btn'));
    expect(screen.getByTestId('ir-review-feedback')).toHaveTextContent(
      'A specific corrected cause is required.'
    );

    // Valid corrected payload submitted -> 403 denied, original finding preserved
    fireEvent.change(screen.getByLabelText(/Corrected Root Cause/i), {
      target: { value: 'mechanical_overload' },
    });
    fireEvent.click(screen.getByTestId('ir-submit-review-btn'));

    await waitFor(() => {
      expect(screen.getByTestId('ir-review-feedback')).toHaveTextContent(
        'Engineer review permission denied'
      );
    });
    expect(screen.getByTestId('ir-leading-cause')).toHaveTextContent('overheating');
  });
});
