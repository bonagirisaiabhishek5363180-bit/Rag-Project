const RAW_API_BASE_URL = (import.meta.env.VITE_API_URL || '').trim();
export const API_BASE_URL = RAW_API_BASE_URL.replace(/\/+$/, '');

export function apiUrl(path) {
  if (!path || typeof path !== 'string') return path;
  if (!path.startsWith('/')) return path;
  return `${API_BASE_URL}${path}`;
}
