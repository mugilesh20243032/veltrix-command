import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api } from '../services/api';
import { UNAUTHORIZED_EVENT, clearToken, getToken, setToken } from '../services/config';

/**
 * Who is using the app.
 *
 *   loading    asking the server how it is configured and whether the stored token is still good
 *   guest      no login is needed (local install, or a public demo where signing in is optional)
 *   signed_in  a valid account
 *   anonymous  the server requires an account and there is none: the login screen is shown
 *
 * The token lives in localStorage so a reload keeps the session. Signing out only forgets it in this browser: the server
 * holds no session to end, so a copied token stays valid until it expires (ACCESS_TOKEN_TTL_MINUTES).
 */
const defaultValue = {
  status: 'guest', mode: 'off', registrationOpen: false, user: null, loginOpen: false,
  login: async () => {}, register: async () => {}, logout: () => {}, openLogin: () => {}, closeLogin: () => {},
};

const AuthContext = createContext(defaultValue);

/** The message the server gave ("Invalid email or password."), not the transport wrapper around it. */
export function friendlyError(error) {
  const raw = String((error && error.message) || error || 'Something went wrong.');
  const body = raw.replace(/^API Error \d+:\s*/, '');
  try {
    const parsed = JSON.parse(body);
    if (typeof parsed.detail === 'string') return parsed.detail;
    if (Array.isArray(parsed.detail) && parsed.detail[0]?.msg) return parsed.detail[0].msg;
  } catch (_) { /* not JSON */ }
  if (/failed to fetch|networkerror|load failed/i.test(raw)) return 'Cannot reach the server. Is the backend running?';
  return body || raw;
}

export function AuthProvider({ children }) {
  const [state, setState] = useState({ status: 'loading', mode: 'off', registrationOpen: true, user: null });
  const [loginOpen, setLoginOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      let config = { mode: 'off', login_required: false, registration_open: true };
      try { config = await api.getAuthMode(); } catch (_) { /* the boot screen explains an unreachable backend */ }
      let user = null;
      if (config.mode !== 'off' && getToken()) {
        try { user = await api.me(); } catch (_) { clearToken(); }
      }
      if (cancelled) return;
      setState({
        mode: config.mode,
        registrationOpen: config.registration_open !== false,
        user,
        status: user ? 'signed_in' : (config.login_required ? 'anonymous' : 'guest'),
      });
    })();
    return () => { cancelled = true; };
  }, []);

  // Any 401 from the API means the token is missing, expired or revoked: back to the login screen.
  useEffect(() => {
    const onUnauthorized = () => setState((s) => (s.status === 'loading' ? s : { ...s, user: null, status: 'anonymous' }));
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  const accept = useCallback((response) => {
    setToken(response.access_token);
    setLoginOpen(false);
    setState((s) => ({ ...s, user: response.user, status: 'signed_in' }));
  }, []);

  // requireAdmin: the Admin tab of the login screen. An ordinary account is turned away before its token is stored.
  const login = useCallback(async (email, password, { requireAdmin = false } = {}) => {
    const response = await api.login(email, password);
    if (requireAdmin && response.user?.plan !== 'owner') {
      throw new Error('API Error 403: {"detail":"This account is not an administrator. Use the User tab."}');
    }
    accept(response);
  }, [accept]);
  const register = useCallback(async (email, password, displayName) => accept(await api.register(email, password, displayName)), [accept]);

  const logout = useCallback(() => {
    clearToken();
    setState((s) => ({ ...s, user: null, status: s.mode === 'required' ? 'anonymous' : 'guest' }));
  }, []);

  const value = useMemo(() => ({
    ...state, loginOpen, login, register, logout,
    openLogin: () => setLoginOpen(true), closeLogin: () => setLoginOpen(false),
  }), [state, loginOpen, login, register, logout]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  return useContext(AuthContext);
}
