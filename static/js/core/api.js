// Secure API client with automatic CSRF header injection & unified error handling (Agent 5)
import { store, setState } from './store.js';

export class ApiError extends Error {
  constructor(status, code, message, details = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request(method, path, { json, formData } = {}) {
  const headers = {};
  let body;
  if (store.csrfToken && !['GET', 'HEAD'].includes(method)) {
    headers['X-CSRF-Token'] = store.csrfToken;
  }
  if (formData) {
    body = formData;
  } else if (json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(json);
  }
  const resp = await fetch(path, {
    method,
    headers,
    body,
    credentials: 'same-origin',
  });
  const ctype = resp.headers.get('content-type') || '';
  if (!resp.ok) {
    let err = { code: 'HTTP_ERROR', message: `Request failed (${resp.status})`, details: {} };
    if (ctype.includes('application/json')) {
      try {
        const d = await resp.json();
        if (d.error) err = d.error;
      } catch { /* ignore */ }
    }
    throw new ApiError(resp.status, err.code, err.message, err.details || {});
  }
  if (ctype.includes('application/json')) return resp.json();
  return resp.text();
}

export const api = {
  get: (p) => request('GET', p),
  post: (p, json) => request('POST', p, { json }),
  postForm: (p, formData) => request('POST', p, { formData }),
  patch: (p, json) => request('PATCH', p, { json }),
  del: (p) => request('DELETE', p),
  async refreshAuth() {
    const res = await api.get('/api/auth/me');
    setState({
      user: res.user,
      csrfToken: res.csrf_token,
      unreadNotifications: res.unread_notifications || 0,
    });
    return res.user;
  },
  async loadMeta() {
    const m = await api.get('/api/meta');
    setState({ meta: m });
    return m;
  },
};
