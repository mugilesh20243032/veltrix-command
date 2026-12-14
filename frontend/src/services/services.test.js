import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  UNAUTHORIZED_EVENT, authHeaders, clearToken, getToken, resolveApiBase, resolveWsBase, setToken, withToken,
} from './config';

describe('API address resolution', () => {
  it('uses VITE_API_BASE when set, without a trailing slash', () => {
    expect(resolveApiBase('https://api.example.com/', { port: '' })).toBe('https://api.example.com');
  });
  it('is same-origin by default (nginx or the dev proxy forwards /api)', () => {
    expect(resolveApiBase('', { port: '80' })).toBe('');
    expect(resolveApiBase(undefined, { port: '' })).toBe('');
  });
  it('falls back to localhost:8000 only for the local dev port', () => {
    expect(resolveApiBase('', { port: '3000' })).toBe('http://localhost:8000');
  });
  it('derives the WebSocket address from the API address', () => {
    expect(resolveWsBase('https://api.example.com', {})).toBe('wss://api.example.com');
    expect(resolveWsBase('http://localhost:8000', {})).toBe('ws://localhost:8000');
    expect(resolveWsBase('', { protocol: 'https:', host: 'app.example.com' })).toBe('wss://app.example.com');
    expect(resolveWsBase('', { protocol: 'http:', host: 'localhost:3000' })).toBe('ws://localhost:3000');
  });
});

describe('token handling', () => {
  beforeEach(() => window.localStorage.clear());

  it('stores, reads and clears the token', () => {
    expect(getToken()).toBeNull();
    setToken('abc');
    expect(getToken()).toBe('abc');
    clearToken();
    expect(getToken()).toBeNull();
  });

  it('adds the Authorization header only when logged in', () => {
    expect(authHeaders({ A: '1' })).toEqual({ A: '1' });
    setToken('t0k');
    expect(authHeaders({ A: '1' })).toEqual({ A: '1', Authorization: 'Bearer t0k' });
  });

  it('puts the token on WebSocket URLs, keeping existing query strings', () => {
    expect(withToken('ws://h/ws')).toBe('ws://h/ws');
    setToken('a b');
    expect(withToken('ws://h/ws')).toBe('ws://h/ws?token=a%20b');
    expect(withToken('ws://h/ws?x=1')).toBe('ws://h/ws?x=1&token=a%20b');
  });
});

describe('REST client', () => {
  let api;
  beforeEach(async () => {
    window.localStorage.clear();
    vi.resetModules();
    ({ api } = await import('./api'));
  });
  afterEach(() => vi.unstubAllGlobals());

  const respond = (status, body = {}) => vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300, status, statusText: 'x', json: async () => body, text: async () => JSON.stringify(body),
  });

  it('sends JSON and the bearer token', async () => {
    const fetchMock = respond(200, { ok: true });
    vi.stubGlobal('fetch', fetchMock);
    setToken('tkn');
    await api.getAgents();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url.endsWith('/api/agents')).toBe(true);
    expect(init.headers).toMatchObject({ 'Content-Type': 'application/json', Authorization: 'Bearer tkn' });
  });

  it('keeps Content-Type when a caller passes its own headers (regression)', async () => {
    const fetchMock = respond(200, {});
    vi.stubGlobal('fetch', fetchMock);
    await api.login('a@b.co', 'a long password');
    expect(fetchMock.mock.calls[0][1].headers['Content-Type']).toBe('application/json');
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ email: 'a@b.co', password: 'a long password' });
  });

  it('on 401 forgets the token and tells the app to show the login screen', async () => {
    vi.stubGlobal('fetch', respond(401, { detail: 'Authentication required' }));
    setToken('stale');
    const heard = vi.fn();
    window.addEventListener(UNAUTHORIZED_EVENT, heard);
    await expect(api.getAgents()).rejects.toThrow(/401/);
    window.removeEventListener(UNAUTHORIZED_EVENT, heard);
    expect(getToken()).toBeNull();
    expect(heard).toHaveBeenCalledTimes(1);
  });

  it('surfaces server errors without clearing the session', async () => {
    vi.stubGlobal('fetch', respond(500, { detail: 'boom' }));
    setToken('good');
    await expect(api.getAgents()).rejects.toThrow(/500/);
    expect(getToken()).toBe('good');
  });
});

describe('agent display names for speech', () => {
  it('speaks the agent name, not the routing key', async () => {
    const { setCatalog, displayNameFor } = await import('./catalogStore');
    setCatalog({ agents: [{ key: 'echo', name: 'Ethan' }, { key: 'dev', name: 'Devon' }, { key: 'story', name: 'Stella' }] });
    expect(displayNameFor('echo')).toBe('Ethan');
    expect(displayNameFor('DEV')).toBe('Devon');
    expect(displayNameFor('story')).toBe('Stella');
  });
  it('falls back to a capitalised key (never all capitals, which speech spells out)', async () => {
    const { setCatalog, displayNameFor } = await import('./catalogStore');
    setCatalog(null);
    expect(displayNameFor('tara')).toBe('Tara');
    expect(displayNameFor('')).toBe('Maya');
  });
});
