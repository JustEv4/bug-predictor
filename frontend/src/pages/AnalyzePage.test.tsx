import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { api } from '../api/client';
import { AnalyzePage } from './AnalyzePage';
import { ResultsPage } from './ResultsPage';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>();
  return { ...actual, api: { ...actual.api, submitCode: vi.fn(), getAnalysis: vi.fn() } };
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function renderAnalyzePage() {
  return render(
    <MemoryRouter initialEntries={['/app/analyze']}>
      <Routes><Route path="/app/analyze" element={<AnalyzePage />} /></Routes>
    </MemoryRouter>,
  );
}

describe('AnalyzePage input controls', () => {
  it('exposes the mode buttons as a labelled group with pressed state', () => {
    renderAnalyzePage();
    const group = screen.getByRole('group', { name: 'Type d’entrée' });
    expect(group).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Code Python' }).getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByRole('button', { name: 'Dépôt GitHub' }).getAttribute('aria-pressed')).toBe('false');
  });

  it('enforces the source limit in UTF-8 bytes, not character count', () => {
    renderAnalyzePage();
    const source = screen.getByLabelText('Code Python') as HTMLTextAreaElement;
    fireEvent.change(source, { target: { value: 'é'.repeat(1_000_001) } });
    expect(screen.getByText(/2 000 002 \/ 2 000 000 octets/)).toBeTruthy();
    expect((screen.getByRole('button', { name: /Lancer l’analyse/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('submits Python source and shows the queued state without inventing a prediction', async () => {
    vi.mocked(api.submitCode).mockResolvedValue({
      analysis_id: 'analysis-test-1',
      status: 'queued',
      file_count: 1,
    });
    vi.mocked(api.getAnalysis).mockResolvedValue({
      id: 'analysis-test-1',
      status: 'queued',
      input_type: 'source',
      created_at: '2026-12-05T12:00:00Z',
      updated_at: '2026-12-05T12:00:00Z',
      finished_at: null,
      file_count: 1,
      processed_count: 0,
      error_code: null,
      error_message: null,
    });

    render(
      <MemoryRouter initialEntries={['/app/analyze']}>
        <Routes>
          <Route path="/app/analyze" element={<AnalyzePage />} />
          <Route path="/app/analyses/:analysisId" element={<ResultsPage />} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByLabelText('Code Python'), { target: { value: 'print(1)\n' } });
    fireEvent.click(screen.getByRole('button', { name: /Lancer l’analyse/ }));

    expect(await screen.findByRole('heading', { name: 'Votre analyse attend son tour.' })).toBeTruthy();
    expect(api.submitCode).toHaveBeenCalledWith('print(1)\n', 'snippet.py');
    expect(api.getAnalysis).toHaveBeenCalledWith('analysis-test-1');
    expect(screen.getByText('0 / 1 fichiers traités')).toBeTruthy();
  });
});
