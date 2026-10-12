// API client: one place for the base URL, auth header and error handling.
// Every call either resolves with parsed JSON or rejects with an ApiError whose
// message is safe to show to the user.
import { session } from './state.js';

export const API_BASE = (() => {
  if (window.AGRIVERSE_API) return window.AGRIVERSE_API;
  const { protocol, hostname, port, origin } = window.location;
  if (protocol === 'file:') return 'http://127.0.0.1:8000/api/v1';
  const local = hostname === 'localhost' || hostname === '127.0.0.1';
  // Opened from a separate static dev server (Live Server, Vite, http.server...) -> backend on :8000.
  // Otherwise the backend serves the frontend itself, so the API is on the same origin.
  const staticDevPorts = ['5500', '5501', '5173', '3000', '8080'];
  if (local && staticDevPorts.includes(port)) return 'http://127.0.0.1:8000/api/v1';
  return `${origin}/api/v1`;
})();

export class ApiError extends Error {
  constructor(status, message, detail) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

function messageFrom(status, body) {
  const d = body && body.detail;
  if (typeof d === 'string') return d;
  if (d && typeof d === 'object' && !Array.isArray(d) && d.message) return d.message;
  if (Array.isArray(d)) return d.map((e) => e.msg || String(e)).join('; ');
  if (status === 401) return 'Please log in to continue.';
  if (status === 403) return 'You do not have permission to do this.';
  if (status === 404) return 'Not found.';
  if (status === 413) return 'The file is too large.';
  if (status === 429) return 'Too many requests. Please wait a minute and try again, or log in.';
  if (status >= 500) return 'The server had a problem. Please try again in a moment.';
  return `Request failed (${status}).`;
}

export async function request(path, { method = 'GET', body, form, query, raw = false, auth = true } = {}) {
  const url = new URL(API_BASE + path);
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, v);
    }
  }
  const headers = {};
  if (auth && session.token) headers.Authorization = `Bearer ${session.token}`;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }

  let res;
  try {
    res = await fetch(url, { method, headers, body: payload });
  } catch {
    throw new ApiError(0, 'Cannot reach the AgriVerse server. Check your internet connection and try again.');
  }

  if (res.status === 401 && auth && session.token) {
    session.clear();
    window.dispatchEvent(new CustomEvent('auth:expired'));
  }
  if (!res.ok) {
    let parsed = null;
    try { parsed = await res.json(); } catch { /* non-JSON error body */ }
    throw new ApiError(res.status, messageFrom(res.status, parsed), parsed && parsed.detail);
  }
  if (raw) return res;
  const text = await res.text();
  return text ? JSON.parse(text) : null;
}

export const api = {
  get: (path, query) => request(path, { query }),
  post: (path, body, query) => request(path, { method: 'POST', body, query }),
  put: (path, body) => request(path, { method: 'PUT', body }),
  del: (path) => request(path, { method: 'DELETE' }),
  upload: (path, form) => request(path, { method: 'POST', form }),
  // Authenticated image -> object URL (img tags cannot send the bearer header)
  async imageUrl(path, query) {
    const res = await request(path, { query, raw: true });
    return URL.createObjectURL(await res.blob());
  },
};

export async function checkHealth() {
  const root = API_BASE.replace(/\/api\/v1$/, '');
  try {
    const res = await fetch(`${root}/health`);
    return res.ok;
  } catch {
    return false;
  }
}
