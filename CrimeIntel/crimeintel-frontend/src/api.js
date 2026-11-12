// Helper functions for sending requests from React to the Python backend.
// Read the backend URL from the .env file (or use the local default).
export const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '');

// Add optional filters to a request URL.
export function withQuery(path, values = {}) {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(values)) {
    if (value !== undefined && value !== null && value !== '') {
      query.set(name, String(value));
    }
  }
  if (query.size === 0) {
    return path;
  }
  return `${path}?${query.toString()}`;
}

// Send a request and turn API errors into readable messages.
export async function api(path, { method = 'GET', body, token, signal } = {}) {
  // Build the request settings.
  const headers = {};
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const options = { method, signal, headers };
  if (body !== undefined) {
    options.body = JSON.stringify(body);
  }

  // Ask Python for the requested information.
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, options);
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new Error(`Cannot reach the Python backend at ${API_BASE}. Start FastAPI and check its CORS settings.`);
  }

  // Read JSON unless this was a successful DELETE request (204).
  let payload = null;
  if (response.status !== 204) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  }

  // Display a useful message if Python returned an error.
  if (!response.ok) {
    let message = `Request failed (HTTP ${response.status})`;
    const detail = payload?.detail;
    if (typeof detail === 'string') {
      message = detail;
    } else if (Array.isArray(detail)) {
      message = detail.map(item => item.msg).join('; ');
    }
    const requestError = new Error(message);
    requestError.status = response.status;
    throw requestError;
  }

  return payload;
}
