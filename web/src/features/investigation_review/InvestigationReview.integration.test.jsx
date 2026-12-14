import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { InvestigationReview } from './InvestigationReview';

const LIVE_API_BASE = process.env.CDT_TEST_API_URL || 'http://127.0.0.1:18090';

describe('InvestigationReview Live Backend Integration Tests', () => {
  it('fetches seeded overheating & vibration investigations, resolves citations, and enforces RBAC + tenant masking', async () => {
    const { rerender } = render(
      <InvestigationReview
        machineId="machine-lathe-01"
        sessionToken="token-admin-motorcorp"
        apiBaseUrl={LIVE_API_BASE}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('ir-leading-cause')).toHaveTextContent('overheating');
    });

    // Citation resolution against live backend using ledger citation ev-doc-1 -> doc:rev-lathe-manual-1:pas-cooling-01
    fireEvent.click(screen.getByTestId('ir-cite-ev-doc-1'));
    await waitFor(() => {
      expect(screen.getByTestId('ir-citation-inspector')).toHaveTextContent(
        'obstructed cooling shroud intake louvers'
      );
    });

    // Switch to seeded vibration job and verify missing spectral feature disclosure
    fireEvent.click(screen.getByTestId('ir-job-tab-job-seed-vib-02'));
    await waitFor(() => {
      expect(screen.getByTestId('ir-uncertainty')).toHaveTextContent('Uncertainty: high');
      const missingEls = screen.getAllByTestId('ir-missing-measurements');
      expect(missingEls.length).toBeGreaterThanOrEqual(1);
      expect(missingEls[0]).toHaveTextContent('bearing_spectral_feature');
    });

    // Switch to read-only viewer token -> 403 on review POST, original finding preserved
    rerender(
      <InvestigationReview
        machineId="machine-lathe-01"
        sessionToken="token-viewer-motorcorp"
        apiBaseUrl={LIVE_API_BASE}
      />
    );
    await waitFor(() => {
      expect(screen.getByTestId('ir-leading-cause')).toHaveTextContent('overheating');
    });
    fireEvent.click(screen.getByRole('button', {name: 'Engineer review'}));
    fireEvent.change(screen.getByLabelText(/Engineering Rationale/i), {
      target: { value: 'Viewer attempting unauthorized confirmation' },
    });
    fireEvent.click(screen.getByTestId('ir-submit-review-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('ir-review-feedback')).toHaveTextContent(
        'Engineer review permission denied'
      );
    });
    expect(screen.getByTestId('ir-leading-cause')).toHaveTextContent('overheating');

    // Authorized engineer submits review + outcome, verifying append-only history and immutable finding
    rerender(
      <InvestigationReview
        machineId="machine-lathe-01"
        sessionToken="token-admin-motorcorp"
        apiBaseUrl={LIVE_API_BASE}
      />
    );
    await waitFor(() => {
      expect(screen.getByTestId('ir-leading-cause')).toHaveTextContent('overheating');
    });
    fireEvent.click(screen.getByRole('button', {name: 'Engineer review'}));
    fireEvent.change(screen.getByLabelText(/Engineering Rationale/i), {
      target: { value: 'Verified shroud louver blockage during lathe inspection.' },
    });
    fireEvent.click(screen.getByTestId('ir-submit-review-btn'));

    await waitFor(() => {
      expect(screen.getByTestId('ir-review-feedback')).toHaveTextContent('Review saved (confirmed)');
      expect(screen.getByTestId('ir-current-decision')).toHaveTextContent('confirmed (overheating)');
      expect(screen.getByTestId('ir-promoted-case')).toHaveTextContent('lcase-job-seed-overheat-01');
    });

    fireEvent.change(screen.getByLabelText(/Maintenance Intervention Taken/i), {
      target: { value: 'Cleared dust from intake louvers' },
    });
    fireEvent.change(screen.getByLabelText(/Observed Post-Intervention Result/i), {
      target: { value: 'Motor temperature returned to 65 C nominal' },
    });
    fireEvent.click(screen.getByTestId('ir-submit-outcome-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('ir-outcome-feedback')).toHaveTextContent(
        'Intervention outcome recorded and versioned.'
      );
      expect(screen.getByTestId('ir-outcome-history')).toHaveTextContent(
        'Cleared dust from intake louvers'
      );
    });
    // Original AI finding remains immutable
    expect(screen.getByTestId('ir-leading-cause')).toHaveTextContent('overheating');

    // Cross-tenant foreign session receives masked denial with zero stale MotorCorp data
    rerender(
      <InvestigationReview
        machineId="machine-lathe-01"
        sessionToken="token-admin-foreign"
        apiBaseUrl={LIVE_API_BASE}
      />
    );
    expect(screen.queryByTestId('ir-leading-cause')).toBeNull();
    await waitFor(() => {
      expect(screen.getByTestId('ir-error')).toHaveTextContent(
        'Machine not found or access denied'
      );
    });
    expect(screen.queryByTestId('ir-leading-cause')).toBeNull();
  });
});
