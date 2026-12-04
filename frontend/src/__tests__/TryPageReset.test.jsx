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
  it('sends a starter suggestion through the normal RAG query endpoint', async () => {
    const requests = [];
    global.fetch = vi.fn((url, options = {}) => {
      if (url.includes('/api/documents')) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({
            documents: [{ name: 'guide.pdf', type: 'pdf', meta: '12 KB' }],
            total_chunks: 4,
          }),
        });
      }

      if (url.includes('/api/query')) {
        requests.push(JSON.parse(options.body));
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({
            answer: 'The documents describe their main topics [1].',
            model: 'fake-model',
            contexts: ['Document excerpt'],
            sources: ['guide.pdf'],
          }),
        });
      }

      return Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
    });

    await act(async () => {
      render(
        <BrowserRouter>
          <AuthProvider>
            <TryPage />
          </AuthProvider>
        </BrowserRouter>
      );
    });

    const prompt = 'Can you summarize the main information in these documents?';
    fireEvent.click(screen.getByRole('button', { name: `Ask: ${prompt}` }));

    expect(await screen.findByText('The documents describe their main topics [1].')).toBeInTheDocument();
    expect(requests).toEqual([{ query: prompt }]);
  });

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

  it('shows retrieved chunks without source metadata and does not reuse a prior refusal as history', async () => {
    const requests = [];
    global.fetch = vi.fn((url, options = {}) => {
      if (url.includes('/api/documents')) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({
            documents: [{ name: 'guide.pdf', type: 'pdf', meta: '12 KB' }],
            total_chunks: 4,
          }),
        });
      }

      if (url.includes('/api/query')) {
        requests.push(JSON.parse(options.body));
        const data = requests.length === 1
          ? {
            answer: 'I could not find enough information in the provided documents to answer this question confidently.',
            model: 'abstained-by-gate',
            contexts: [],
            sources: [],
            gate: { decision: 'empty' },
          }
          : {
            answer: 'The excerpts introduce Python resources.',
            model: 'fake-model',
            contexts: ['Retrieved excerpt text'],
            sources: [],
            gate: { decision: 'ok' },
          };
        return Promise.resolve({ ok: true, json: () => Promise.resolve(data) });
      }

      return Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
    });

    await act(async () => {
      render(
        <BrowserRouter>
          <AuthProvider>
            <TryPage />
          </AuthProvider>
        </BrowserRouter>
      );
    });

    const input = screen.getByRole('textbox', { name: /ask a question across your documents/i });
    const firstQuery = 'What are the key concepts and summaries covered in the documents?';
    fireEvent.change(input, { target: { value: firstQuery } });
    fireEvent.submit(input.closest('form'));

    expect(await screen.findByText(/No source passages were returned/i)).toBeInTheDocument();
    expect(screen.getByText(/search status: empty/i)).toBeInTheDocument();

    fireEvent.change(input, { target: { value: 'Summarize the Python material.' } });
    fireEvent.submit(input.closest('form'));

    expect(await screen.findByText('The excerpts introduce Python resources.')).toBeInTheDocument();
    expect(requests[1].history).toEqual([{ role: 'user', content: firstQuery }]);

    fireEvent.click(screen.getByRole('button', { name: 'Inspect retrieved document chunks' }));
    expect(await screen.findByText('Retrieved excerpt text')).toBeInTheDocument();
    expect(screen.getByText('Source not provided')).toBeInTheDocument();
  });

  it('prompts the user to upload documents first when no documents are indexed', async () => {
    const queryCalls = [];
    global.fetch = vi.fn((url) => {
      if (url.includes('/api/documents')) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({ documents: [], total_chunks: 0 }),
        });
      }
      if (url.includes('/api/query')) {
        queryCalls.push(url);
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
    });

    await act(async () => {
      render(
        <BrowserRouter>
          <AuthProvider>
            <TryPage />
          </AuthProvider>
        </BrowserRouter>
      );
    });

    const input = screen.getByRole('textbox', { name: /ask a question across your documents/i });
    fireEvent.change(input, { target: { value: 'Summarize my files' } });
    fireEvent.submit(input.closest('form'));

    expect(await screen.findByText(/Please upload your documents first before asking questions/i)).toBeInTheDocument();
    expect(queryCalls).toEqual([]);
  });

  it('rejects unsupported document formats immediately with a clear message', async () => {
    const uploadCalls = [];
    global.fetch = vi.fn((url) => {
      if (url.includes('/api/documents')) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({ documents: [], total_chunks: 0 }),
        });
      }
      if (url.includes('/api/upload')) {
        uploadCalls.push(url);
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
    });

    const { container } = await act(async () => render(
      <BrowserRouter>
        <AuthProvider>
          <TryPage />
        </AuthProvider>
      </BrowserRouter>
    ));

    const fileInput = container.querySelector('input[type="file"]');
    const unsupportedFile = new File(['MZ'], 'installer.exe', { type: 'application/octet-stream' });
    fireEvent.change(fileInput, { target: { files: [unsupportedFile] } });

    expect(await screen.findByRole('alert')).toHaveTextContent(/We don't support this type of document/i);
    expect(uploadCalls).toEqual([]);
  });
});
