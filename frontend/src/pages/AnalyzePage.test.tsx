import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AnalyzePage } from './AnalyzePage';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>();
  return { ...actual, api: { ...actual.api, submitCode: vi.fn() } };
});

afterEach(() => cleanup());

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
});
