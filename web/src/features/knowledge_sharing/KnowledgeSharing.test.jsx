import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { KnowledgeSharing } from './KnowledgeSharing';

describe('KnowledgeSharing Unit Tests', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    global.fetch = originalFetch;
  });

  it('displays minimized preview, excluded fields, publishes immutable version, and supports withdrawal', async () => {
    let published = false;
    let withdrawn = false;
    global.fetch = vi.fn().mockImplementation((url) => {
      const s = String(url);
      if (s.includes('/v1/local-cases')) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            local_cases: [
              { case_id: 'lcase-job-1', version: '1.0', confirmed_cause: 'overheating' },
            ],
          }),
        });
      }
      if (s.includes('/v1/publications') && !s.includes('/withdrawals')) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            publications: published
              ? [
                  {
                    case_id: 'sc-lcase-job-1',
                    version: '1.0',
                    status: withdrawn ? 'withdrawn' : 'published',
                    confirmed_cause: 'overheating',
                    source_alias: 'participant-4a12',
                    audience_scope: 'all_participants',
                    fault_signature: 'Blocked intake louvers',
                  },
                ]
              : [],
          }),
        });
      }
      if (s.includes('/publication-previews')) {
        return Promise.resolve({
          ok: true,
          status: 201,
          json: async () => ({
            preview: {
              preview_id: 'prev-01',
              source_case_id: 'lcase-job-1',
              preview_digest: 'abcdef1234567890abcdef1234567890',
              excluded_fields: ['excluded:tenant_id(org_a)', 'excluded:machine_id(m_1)'],
              payload: {
                confirmed_cause: 'overheating',
                operating_regime: 'nominal',
                fault_signature: 'Blocked intake louvers',
              },
            },
          }),
        });
      }
      if (s.includes('/cases/lcase-job-1/publications')) {
        published = true;
        return Promise.resolve({
          ok: true,
          status: 201,
          json: async () => ({
            publication: { case_id: 'sc-lcase-job-1', version: '1.0', status: 'published' },
          }),
        });
      }
      if (s.includes('/withdrawals')) {
        withdrawn = true;
        return Promise.resolve({
          ok: true,
          json: async () => ({
            publication: { case_id: 'sc-lcase-job-1', version: '1.0', status: 'withdrawn' },
          }),
        });
      }
      return Promise.reject(new Error(`Unexpected URL ${s}`));
    });

    render(<KnowledgeSharing sessionToken="tok-pub" />);

    await waitFor(() => {
      expect(screen.getByTestId('ks-preview-btn')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('ks-preview-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('ks-preview-box')).toHaveTextContent('excluded:tenant_id(org_a)');
    });

    fireEvent.click(screen.getByTestId('ks-publish-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('ks-pub-list')).toHaveTextContent('sc-lcase-job-1 v1.0');
    });

    fireEvent.click(screen.getByTestId('ks-withdraw-sc-lcase-job-1-1.0'));
    await waitFor(() => {
      expect(screen.getByTestId('ks-pub-list')).toHaveTextContent('withdrawn');
    });
  });

  it('clears state immediately on session switch without retaining stale exchange entries', async () => {
    global.fetch = vi.fn().mockImplementation((url) => {
      const s = String(url);
      if (s.includes('/v1/local-cases')) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            local_cases: [{ case_id: 'lcase-sec-1', version: '1.0', confirmed_cause: 'overheating' }],
          }),
        });
      }
      return Promise.resolve({
        ok: true,
        json: async () => ({ publications: [] }),
      });
    });

    const { rerender } = render(<KnowledgeSharing sessionToken="tok-a" />);
    await waitFor(() => {
      expect(screen.getByTestId('ks-preview-btn')).toBeInTheDocument();
    });

    rerender(<KnowledgeSharing sessionToken="" />);
    expect(screen.queryByTestId('ks-preview-btn')).toBeNull();
  });

  it('preselects the exact reviewed case ID and version when opened via handoff and rejects unavailable target cleanly', async () => {
    const previewRequests = [];
    const publishRequests = [];
    global.fetch = vi.fn().mockImplementation(async (url, opts = {}) => {
      const s = String(url);
      if (s.includes('/v1/local-cases')) {
        return {
          ok: true,
          json: async () => ({
            local_cases: [
              { case_id: 'lcase-job-62ae', version: '1.0', confirmed_cause: 'overheating' },
              { case_id: 'lcase-job-d27a', version: '2.0', confirmed_cause: 'mechanical_overload' },
            ],
          }),
        };
      }
      if (s.includes('/v1/publications') && !s.includes('/withdrawals')) {
        return { ok: true, json: async () => ({ publications: [] }) };
      }
      if (s.includes('/publication-previews')) {
        previewRequests.push({ url: s, body: JSON.parse(opts.body) });
        return {
          ok: true,
          status: 201,
          json: async () => ({
            preview: {
              preview_id: 'prev-02',
              source_case_id: 'lcase-job-d27a',
              source_case_version: '2.0',
              preview_digest: 'digest-2',
              excluded_fields: ['excluded:tenant_id(org_a)'],
              payload: {
                confirmed_cause: 'mechanical_overload',
                operating_regime: 'nominal',
                fault_signature: 'Overload on second case',
              },
            },
          }),
        };
      }
      if (s.includes('/publications') && opts.method === 'POST') {
        publishRequests.push({ url: s, body: JSON.parse(opts.body) });
        return {
          ok: true,
          status: 201,
          json: async () => ({
            publication: {
              case_id: 'sc-lcase-job-d27a',
              source_case_id: 'lcase-job-d27a',
              source_case_version: '2.0',
              version: '1.0',
              status: 'published',
            },
          }),
        };
      }
      return { ok: false, json: async () => ({ error: 'Unexpected' }) };
    });

    const { rerender } = render(
      <KnowledgeSharing
        sessionToken="tok-pub"
        initialCaseId="lcase-job-d27a"
        initialCaseVersion="2.0"
      />
    );

    await waitFor(() => {
      const sel = screen.getByLabelText('Reviewed case');
      expect(sel.value).toContain('lcase-job-d27a');
    });

    fireEvent.click(screen.getByTestId('ks-preview-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('ks-preview-box')).toHaveTextContent('mechanical_overload');
    });
    expect(previewRequests[0].url).toContain('/cases/lcase-job-d27a/publication-previews');
    expect(previewRequests[0].body.version).toBe('2.0');

    fireEvent.click(screen.getByTestId('ks-publish-btn'));
    await waitFor(() => {
      expect(publishRequests[0].url).toContain('/cases/lcase-job-d27a/publications');
      expect(screen.getByTestId('ks-feedback')).toHaveTextContent('sc-lcase-job-d27a');
    });

    // If requested case is unavailable, warn clearly and require explicit manual selection
    rerender(
      <KnowledgeSharing
        sessionToken="tok-pub"
        initialCaseId="lcase-missing-999"
        initialCaseVersion="1.0"
      />
    );
    await waitFor(() => {
      expect(screen.getByTestId('ks-feedback')).toHaveTextContent('lcase-missing-999');
    });
    expect(screen.getByLabelText('Reviewed case').value).toBe('');
  });

  it('displays plain-language helped vs withheld CVFKS compatibility examples for the active machine', async () => {
    global.fetch = vi.fn().mockImplementation(async (url) => {
      const s = String(url);
      if (s.includes('/v1/local-cases')) {
        return { ok: true, json: async () => ({ local_cases: [] }) };
      }
      if (s.includes('/v1/publications')) {
        return { ok: true, json: async () => ({ publications: [] }) };
      }
      if (s.includes('/v1/exchange/examples')) {
        return {
          ok: true,
          json: async () => ({
            machine_id: 'machine-pump-drive-01',
            machine_name: 'Coolant Pump #1',
            available_features: ['rpm', 'temperature', 'vibration'],
            helped_examples: [
              {
                case_id: 'sc-heat-1',
                version: '1.0',
                source_alias: 'Plant Partner B',
                confirmed_cause: 'overheating',
                action: 'Flushed cooling shroud',
                outcome_summary: 'Settled at 64 C',
                plain_reason: 'Compatible precedent from Plant Partner B: this machine shares the asset category and sensors.',
              },
            ],
            withheld_examples: [
              {
                case_id: 'sc-vib-2',
                version: '1.0',
                source_alias: 'Heavy Stamping Partner',
                confirmed_cause: 'bearing_degradation',
                plain_reason: 'Withheld to prevent misdiagnosis: requires bearing_spectral_feature which this machine lacks.',
              },
            ],
          }),
        };
      }
      return { ok: false, json: async () => ({}) };
    });

    render(<KnowledgeSharing sessionToken="tok-pub" selectedMachineId="machine-pump-drive-01" />);

    await waitFor(() => {
      expect(screen.getByTestId('ks-compatibility-comparison')).toBeInTheDocument();
    });
    expect(screen.getByTestId('ks-helped-examples')).toHaveTextContent(/Compatible precedent from Plant Partner B/i);
    expect(screen.getByTestId('ks-withheld-examples')).toHaveTextContent(/Withheld to prevent misdiagnosis/i);
  });
});
