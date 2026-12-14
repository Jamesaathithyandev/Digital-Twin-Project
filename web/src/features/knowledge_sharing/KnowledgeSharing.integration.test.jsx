import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { KnowledgeSharing } from './KnowledgeSharing';

const LIVE_API_BASE = process.env.CDT_TEST_API_URL || 'http://127.0.0.1:18090';

describe('KnowledgeSharing Live Backend Integration Tests', () => {
  it('promotes, previews, publishes, enforces non-publisher 403, and withdraws on live server', async () => {
    // 1. Confirm seeded investigation on live server so a validated local case exists for MotorCorp
    const revResp = await fetch(
      `${LIVE_API_BASE}/v1/investigations/job-seed-overheat-01/reviews`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: 'Bearer token-admin-motorcorp',
        },
        body: JSON.stringify({
          decision: 'confirmed',
          rationale: 'Confirmed during exchange integration test',
        }),
      }
    );
    expect([200, 201]).toContain(revResp.status);

    // 2. Non-publisher viewer is denied (403) when attempting to generate a sharing preview
    const viewerResp = await fetch(
      `${LIVE_API_BASE}/v1/cases/lcase-job-seed-overheat-01/publication-previews`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: 'Bearer token-viewer-motorcorp',
        },
        body: JSON.stringify({ audience_scope: 'all_participants' }),
      }
    );
    expect(viewerResp.status).toBe(403);

    // 3. Render KnowledgeSharing UI as publisher, preview, publish, and withdraw live
    render(
      <KnowledgeSharing
        sessionToken="token-admin-motorcorp"
        apiBaseUrl={LIVE_API_BASE}
        initialCaseId="lcase-job-seed-overheat-01"
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('ks-preview-btn')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('ks-preview-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('ks-preview-box')).toHaveTextContent('excluded:tenant_id(org_motor_corp)');
    });

    fireEvent.click(screen.getByTestId('ks-publish-btn'));
    const receipt = await screen.findByText(/^Published immutable exchange case sc-lcase-job-seed-overheat-01 v/);
    const version = receipt.textContent.match(/ v([\d.]+)\.$/)[1];
    const publicationTitle = `sc-lcase-job-seed-overheat-01 v${version}`;
    fireEvent.click(await screen.findByTestId(`ks-withdraw-sc-lcase-job-seed-overheat-01-${version}`));
    await waitFor(() => {
      expect(screen.getByText(publicationTitle, { exact: true }).closest('li')).toHaveTextContent('withdrawn');
    });
  });
});
