import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, fireEvent, cleanup } from '@testing-library/react';
import { AssistantPage } from './AssistantPage';

describe('AssistantPage grounded Q&A', () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    global.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('answers grounded questions with citations and displays honest insufficient-records state', async () => {
    const requests = [];
    global.fetch = vi.fn().mockImplementation(async (url, opts) => {
      const body = JSON.parse(opts.body);
      requests.push(body);
      if (body.question.includes('intervention')) {
        return {
          ok: true,
          json: async () => ({
            machine_id: 'machine-pump-drive-01',
            machine_name: 'Coolant Pump #1',
            job_id: 'job-99',
            question: body.question,
            answer: 'No maintenance intervention has been recorded yet for Coolant Pump #1.',
            insufficient_records: true,
            grounded: false,
            synthesized_by: 'grounded_extractive',
            citations: [],
            limitations: ['Zero intervention outcomes stored.'],
          }),
        };
      }
      return {
        ok: true,
        json: async () => ({
          machine_id: 'machine-pump-drive-01',
          machine_name: 'Coolant Pump #1',
          job_id: 'job-99',
          question: body.question,
          answer: 'Coolant Pump #1 flagged for overheating above 75 C [cit-1].',
          insufficient_records: false,
          grounded: true,
          synthesized_by: 'grounded_extractive',
          citations: [
            {
              citation_id: 'cit-1',
              source_ref: 'doc:rev-1:pas-1',
              source_type: 'document_passage',
              title: 'Glycol Cooling SOP',
              version: '1.0',
              locator: '§3.2',
              excerpt: 'Flush plate exchanger when housing exceeds 75 C.',
            },
          ],
          limitations: [],
        }),
      };
    });

    render(
      <AssistantPage
        sessionToken="token-admin"
        selectedMachineId="machine-pump-drive-01"
        selectedJobId="job-99"
        machines={[{ machine_id: 'machine-pump-drive-01', display_name: 'Coolant Pump #1' }]}
      />
    );

    fireEvent.click(screen.getByTestId('assistant-preset-0'));
    await waitFor(() => {
      expect(screen.getByTestId('assistant-grounding-0')).toHaveTextContent(/Grounded in records/i);
    });
    expect(screen.getByTestId('assistant-answer-text-0')).toHaveTextContent(/overheating/i);
    expect(requests[0].job_id).toBe('job-99');

    // Open citation excerpt directly
    fireEvent.click(screen.getByTestId('assistant-cit-cit-1'));
    expect(screen.getByTestId('assistant-citation-detail')).toHaveTextContent(/Flush plate exchanger/i);

    // Ask intervention question -> insufficient records warning
    fireEvent.click(screen.getByTestId('assistant-preset-2'));
    await waitFor(() => {
      expect(screen.getByTestId('assistant-grounding-0')).toHaveTextContent(/Insufficient records/i);
    });
  });
});
