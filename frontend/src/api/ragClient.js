const API_BASE_URL = import.meta.env.VITE_API_URL || '';

export async function askQuestion(query, signal, history = []) {
  const response = await fetch(`${API_BASE_URL}/api/query`, {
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
    throw new Error(errorData.detail || errorData.error || `Error ${response.status}: Failed to get answer`);
  }

  return await response.json();
}
