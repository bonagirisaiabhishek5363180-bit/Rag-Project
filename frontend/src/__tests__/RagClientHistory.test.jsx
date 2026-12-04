import { describe, it, expect, vi, afterEach } from 'vitest';
import { askQuestion } from '../api/ragClient';

describe('askQuestion', () => {
  afterEach(() => vi.restoreAllMocks());

  it('sends conversation history for follow-up questions', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, json: async () => ({ answer: 'a' }) });
    await askQuestion('and its units?', undefined, [{ role: 'user', content: 'Green Buildings' }]);
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body).toEqual({ query: 'and its units?', history: [{ role: 'user', content: 'Green Buildings' }] });
  });

  it('keeps the old request shape when there is no history', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, json: async () => ({ answer: 'a' }) });
    await askQuestion('hello');
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ query: 'hello' });
  });

  it('extracts error message from structured AppError JSON responses', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: false,
      status: 401,
      json: async () => ({ error: { code: 'UNAUTHORIZED', message: 'Authentication required. Please log in.' } }),
    });
    await expect(askQuestion('hello')).rejects.toThrow('Authentication required. Please log in.');
  });
});
