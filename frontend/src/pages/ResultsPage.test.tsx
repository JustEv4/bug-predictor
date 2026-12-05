import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { api } from '../api/client';
import { ResultsPage } from './ResultsPage';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>();
  return { ...actual, api: { ...actual.api, getAnalysis: vi.fn() } };
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('ResultsPage terminal states', () => {
  it('announces a cancelled analysis and offers a new analysis', async () => {
    vi.mocked(api.getAnalysis).mockResolvedValue({
      id: 'cancelled-1',
      status: 'cancelled',
      input_type: 'source',
      created_at: '2026-12-05T12:00:00Z',
      updated_at: '2026-12-05T12:01:00Z',
      finished_at: '2026-12-05T12:01:00Z',
      file_count: 1,
      processed_count: 0,
      error_code: 'USER_CANCELLED',
      error_message: 'Arrêt demandé.',
    });

    render(
      <MemoryRouter initialEntries={['/app/analyses/cancelled-1']}>
        <Routes>
          <Route path="/app/analyses/:analysisId" element={<ResultsPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'L’analyse a été annulée.' })).toBeTruthy();
    expect(screen.getByRole('status').textContent).toContain('Arrêt demandé.');
    expect(screen.getByRole('link', { name: 'Lancer une nouvelle analyse' }).getAttribute('href')).toBe('/app/analyze');
  });
});
