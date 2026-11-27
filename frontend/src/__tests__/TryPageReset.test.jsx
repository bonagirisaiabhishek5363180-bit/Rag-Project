import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import TryPage from '../pages/TryPage';
import { AuthProvider } from '../context/AuthContext';

// Mock api client
vi.mock('../api/client', () => ({
  api: {
    auth: {
      getMe: vi.fn().mockResolvedValue({ user: null }),
    },
  },
  ApiError: class ApiError extends Error {},
}));

beforeEach(() => {
  window.scrollTo = vi.fn();
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  global.fetch = vi.fn().mockImplementation((url) => {
    if (url.includes('/api/documents')) {
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ documents: [], total_chunks: 0 }),
      });
    }
    return Promise.resolve({
      ok: true,
      json: () => Promise.resolve({}),
    });
  });
});

describe('TryPage Reset Functionality', () => {
  it('Clicking Reset button clears chat, clears input, and shows visual success feedback', async () => {
    await act(async () => {
      render(
        <BrowserRouter>
          <AuthProvider>
            <TryPage />
          </AuthProvider>
        </BrowserRouter>
      );
    });

    const resetButton = screen.getByRole('button', { name: /reset conversation history and query engine/i });
    expect(resetButton).toBeInTheDocument();

    // Type into query input
    const input = screen.getByPlaceholderText(/ask any question across your documents/i);
    fireEvent.change(input, { target: { value: 'What is hybrid search?' } });
    expect(input.value).toBe('What is hybrid search?');

    // Click reset
    await act(async () => {
      fireEvent.click(resetButton);
    });

    // Check that input is cleared
    expect(input.value).toBe('');

    // Check that reset success badge is shown
    expect(screen.getByText(/reset!/i)).toBeInTheDocument();
    expect(screen.getByText(/conversation reset/i)).toBeInTheDocument();
  });
});
