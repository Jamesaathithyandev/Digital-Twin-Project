import React from 'react';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ManualsPage } from './ManualsPage';

const FACTORIES = [
  { factory_id: 'fac-north', display_name: 'North Machining' },
  { factory_id: 'fac-west', display_name: 'West Utilities' },
];

const EQUIPMENT_BY_FACTORY = {
  'fac-north': [{ equipment_id: 'eq-lathe', display_name: 'CNC Lathe #1', twin_machine_id: 'machine-lathe-01' }],
  'fac-west': [{ equipment_id: 'eq-pump', display_name: 'Coolant Pump #1', twin_machine_id: 'machine-pump-drive-01' }],
};

describe('ManualsPage workflow and permissions', () => {
  const originalFetch = global.fetch;

  afterEach(() => {
    cleanup();
    global.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('previews extracted SOP sections, saves scoped draft, approves, and enforces new revision on edit', async () => {
    let manualsState = [];
    global.fetch = vi.fn(async (url, opts = {}) => {
      const u = String(url);
      if (u.endsWith('/v1/manuals') && (!opts.method || opts.method === 'GET')) {
        return {
          ok: true,
          json: async () => ({
            permissions: { can_author: true, can_approve: true },
            manuals: manualsState,
          }),
        };
      }
      if (u.endsWith('/v1/manuals/extract-preview')) {
        return {
          ok: true,
          json: async () => ({
            filename: 'pump_sop.pdf',
            page_count: 1,
            sections: [
              {
                heading: 'Glycol Strainer Check',
                section_locator: 'Page 1 · §6.4',
                text: 'Overheating pump housing indicates clogged suction strainer.',
                channel_tags: ['temperature'],
                component_tags: ['pump'],
              },
            ],
          }),
        };
      }
      if (u.endsWith('/v1/manuals') && opts.method === 'POST') {
        const body = JSON.parse(opts.body);
        const created = {
          revision_id: 'rev-pump-1',
          document_id: 'doc-pump-1',
          title: body.title,
          source_type: body.source_type,
          revision: body.revision,
          status: 'draft',
          applicable_factory_ids: body.applicable_factory_ids,
          applicable_machine_ids: body.applicable_machine_ids,
          passages: body.sections.map((s, idx) => ({ ...s, passage_id: `pas-${idx + 1}` })),
        };
        manualsState = [created, ...manualsState];
        return { ok: true, json: async () => ({ manual: created }) };
      }
      if (u.endsWith('/v1/manuals/revisions/rev-pump-1/approve')) {
        manualsState = manualsState.map((m) =>
          m.revision_id === 'rev-pump-1' ? { ...m, status: 'approved', approved_by: 'admin-01' } : m
        );
        return { ok: true, json: async () => ({ manual: manualsState[0] }) };
      }
      if (u.endsWith('/v1/manuals/revisions/rev-pump-1/new-revision')) {
        const rev2 = {
          ...manualsState[0],
          revision_id: 'rev-pump-2',
          revision: '2.0',
          status: 'draft',
          supersedes_revision_id: 'rev-pump-1',
        };
        manualsState = [rev2, ...manualsState];
        return { ok: true, json: async () => ({ manual: rev2 }) };
      }
      return { ok: false, json: async () => ({ error: 'Unexpected call' }) };
    });

    render(
      <ManualsPage
        sessionToken="token-admin-motorcorp"
        factories={FACTORIES}
        equipmentByFactory={EQUIPMENT_BY_FACTORY}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('manuals-permission-badge')).toHaveTextContent('Author & approve enabled');
    });

    fireEvent.change(screen.getByTestId('manual-title-input'), {
      target: { value: 'Coolant Pump Suction SOP' },
    });
    fireEvent.change(screen.getByTestId('manual-raw-text'), {
      target: { value: '§6.4 Suction Strainer Check\nCheck strainer before restart.' },
    });
    fireEvent.click(screen.getByTestId('scope-factory-fac-west'));
    fireEvent.click(screen.getByTestId('scope-machine-machine-pump-drive-01'));
    fireEvent.click(screen.getByTestId('btn-extract-preview'));

    await waitFor(() => {
      expect(screen.getByTestId('manuals-extract-preview')).toHaveTextContent('Page 1 · §6.4');
    });

    fireEvent.click(screen.getByTestId('btn-save-draft'));
    await waitFor(() => {
      expect(screen.getByTestId('status-rev-pump-1')).toHaveTextContent('DRAFT');
    });

    fireEvent.click(screen.getByTestId('btn-approve-rev-pump-1'));
    await waitFor(() => {
      expect(screen.getByTestId('status-rev-pump-1')).toHaveTextContent('APPROVED');
    });

    // Once approved, editing starts a new draft revision
    fireEvent.click(screen.getByTestId('btn-new-rev-rev-pump-1'));
    fireEvent.click(screen.getByTestId('btn-save-revision-edit'));
    await waitFor(() => {
      expect(screen.getByTestId('status-rev-pump-2')).toHaveTextContent('DRAFT');
      expect(screen.getByTestId('manual-rev-rev-pump-2')).toHaveTextContent('v2.0');
    });

    // Document type filter tabs cover all 4 knowledge library types cleanly
    expect(screen.getByTestId('filter-doc-manual')).toBeInTheDocument();
    expect(screen.getByTestId('filter-doc-sop')).toBeInTheDocument();
    expect(screen.getByTestId('filter-doc-incident_report')).toBeInTheDocument();
    expect(screen.getByTestId('filter-doc-maintenance_log')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('filter-doc-incident_report'));
    expect(screen.queryByTestId('manual-rev-rev-pump-1')).toBeNull();
    fireEvent.click(screen.getByTestId('filter-doc-sop'));
    expect(screen.getByTestId('manual-rev-rev-pump-1')).toBeInTheDocument();
  });

  it('displays clear extraction error on image-only PDF and read-only badge for viewer account', async () => {
    global.fetch = vi.fn(async (url) => {
      const u = String(url);
      if (u.endsWith('/v1/manuals')) {
        return {
          ok: true,
          json: async () => ({
            permissions: { can_author: false, can_approve: false },
            manuals: [],
          }),
        };
      }
      if (u.endsWith('/v1/manuals/extract-preview')) {
        return {
          ok: false,
          status: 422,
          json: async () => ({
            error: 'No extractable text was found in scanned_sop.pdf. It appears image-only.',
          }),
        };
      }
      return { ok: false, json: async () => ({}) };
    });

    render(
      <ManualsPage
        sessionToken="token-viewer-motorcorp"
        factories={FACTORIES}
        equipmentByFactory={EQUIPMENT_BY_FACTORY}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('manuals-permission-badge')).toHaveTextContent('Read-only observer');
    });

    fireEvent.change(screen.getByTestId('manual-raw-text'), { target: { value: 'Trigger preview error check' } });
    fireEvent.click(screen.getByTestId('btn-extract-preview'));
    await waitFor(() => {
      expect(screen.getByTestId('manuals-feedback')).toHaveTextContent('No extractable text was found');
    });
  });
});
