import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import DashboardPage from '../pages/DashboardPage';

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    user: {
      email: 'maya@example.com',
      profile: {
        display_name: 'Maya Chen',
        avatar_url: null,
      },
    },
  }),
}));

vi.mock('../components/Navbar', () => ({ default: () => null }));
vi.mock('../components/Footer', () => ({ default: () => null }));

describe('DashboardPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({ documents: [{ name: 'guide.pdf' }], total_chunks: 18 }),
    });
  });

  it('shows the workspace action, account links, and live index totals', async () => {
    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    expect(screen.getByRole('heading', { name: 'Dashboard' })).toBeInTheDocument();
    expect(screen.getByText('Maya Chen')).toBeInTheDocument();
    expect(screen.getByText('maya@example.com')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /open rag studio/i })).toHaveAttribute('href', '/try');
    expect(screen.getByRole('link', { name: /edit profile/i })).toHaveAttribute('href', '/profile');
    expect(await screen.findByText('18')).toBeInTheDocument();
    expect(await screen.findByText('guide.pdf')).toBeInTheDocument();
  });

  it('shows a retry action when the index summary cannot be loaded', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    global.fetch
      .mockResolvedValueOnce({ ok: false, status: 503 })
      .mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve({ documents: [], total_chunks: 0 }),
      });

    render(
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    );

    const retry = await screen.findByRole('button', { name: 'Retry' });
    fireEvent.click(retry);

    await waitFor(() => {
      expect(screen.getByText('0')).toBeInTheDocument();
    });
    expect(screen.getByText(/No source documents are indexed yet/i)).toBeInTheDocument();
    expect(global.fetch).toHaveBeenCalledTimes(2);
    consoleError.mockRestore();
  });
});
