import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';

import HowItWorksPage from '../pages/HowItWorksPage';
import ProductPage from '../pages/ProductPage';
import AboutPage from '../pages/AboutPage';
import DocsPage from '../pages/DocsPage';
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

// Mock browser APIs
beforeEach(() => {
  window.scrollTo = vi.fn();
  class MockIntersectionObserver {
    constructor() {}
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  global.IntersectionObserver = MockIntersectionObserver;
});

async function renderWithProviders(ui) {
  let result;
  await act(async () => {
    result = render(
      <BrowserRouter>
        <AuthProvider>{ui}</AuthProvider>
      </BrowserRouter>
    );
  });
  return result;
}

describe('Marketing and Documentation Pages Rendering', () => {
  it('HowItWorksPage renders without crashing and toggles pipeline stage details', async () => {
    await renderWithProviders(<HowItWorksPage />);

    expect(screen.getByRole('heading', { name: /built for deeper/i })).toBeInTheDocument();
    expect(screen.getByText(/01 INGESTION & CHUNKING/i)).toBeInTheDocument();
    expect(screen.getByText(/02 EMBEDDINGS/i)).toBeInTheDocument();

    // Verify stage detail interaction
    const stage2 = screen.getByText(/02 EMBEDDINGS/i).closest('.pipeline-step');
    fireEvent.click(stage2);
    expect(screen.getByText(/sentence-transformers\/all-MiniLM-L6-v2/i)).toBeInTheDocument();
  });

  it('ProductPage renders without crashing', async () => {
    await renderWithProviders(<ProductPage />);
    expect(screen.getByRole('heading', { name: /knowledge/i })).toBeInTheDocument();
  });

  it('AboutPage renders without crashing', async () => {
    await renderWithProviders(<AboutPage />);
    expect(screen.getByRole('heading', { name: /the project/i })).toBeInTheDocument();
  });

  it('DocsPage renders without crashing', async () => {
    await renderWithProviders(<DocsPage />);
    expect(screen.getByRole('heading', { name: /overview/i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /architecture/i })).toBeInTheDocument();
  });
});
