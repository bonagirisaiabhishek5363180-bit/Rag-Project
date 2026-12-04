import { apiUrl } from './config';

export async function askQuestion(query, signal, history = []) {
  const response = await fetch(apiUrl('/api/query'), {
    method: 'POST',
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(history.length ? { query, history } : { query }),
    signal,
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    const message =
      (typeof errorData?.error?.message === 'string' && errorData.error.message) ||
      (typeof errorData?.detail === 'string' && errorData.detail) ||
      (typeof errorData?.error === 'string' && errorData.error) ||
      `Error ${response.status}: Failed to get answer`;
    throw new Error(message);
  }

  return await response.json();
}
