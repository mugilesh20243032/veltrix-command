/**
 * Where the API lives, and who is logged in.
 *
 *  VITE_API_BASE  absolute URL of the backend for a hosted build (e.g. https://api.example.com). Set it at build time.
 *  (unset)        same-origin: the page and the API share a host (nginx or the Vite proxy forwards /api and /ws);
 *                 on port 3000 without a proxy it falls back to http://localhost:8000 for local development.
 */
const TOKEN_KEY = 'veltrix.token';

export function resolveApiBase(explicit, location) {
  const base = String(explicit || '').trim().replace(/\/+$/, '');
  if (base) return base;
  return location && location.port === '3000' ? 'http://localhost:8000' : '';
}

export function resolveWsBase(apiBase, location) {
  if (/^https?:\/\//i.test(apiBase)) return apiBase.replace(/^http/i, 'ws');
  if (!location) return '';
  return `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}`;
}

const loc = typeof window !== 'undefined' ? window.location : undefined;
export const API_BASE = resolveApiBase(import.meta.env && import.meta.env.VITE_API_BASE, loc);
export const WS_BASE = resolveWsBase(API_BASE, loc);

export function getToken() {
  try { return window.localStorage.getItem(TOKEN_KEY); } catch (_) { return null; }
}
export function setToken(token) {
  try { window.localStorage.setItem(TOKEN_KEY, token); } catch (_) { /* storage blocked: session-only */ }
}
export function clearToken() {
  try { window.localStorage.removeItem(TOKEN_KEY); } catch (_) { /* ignore */ }
}

/** Fired whenever the API answers 401, so the UI can show the login screen. */
export const UNAUTHORIZED_EVENT = 'veltrix:unauthorized';

/** Authorization header for direct fetch() calls (the REST client adds it automatically). */
export function authHeaders(extra = {}) {
  const token = getToken();
  return token ? { ...extra, Authorization: `Bearer ${token}` } : { ...extra };
}

/** Append the token to a WebSocket URL: browsers cannot set headers on WebSocket connections. */
export function withToken(url) {
  const token = getToken();
  return token ? `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}` : url;
}
