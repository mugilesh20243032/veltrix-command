import React, { useState } from 'react';
import { friendlyError, useAuth } from '../../context/AuthContext';

const MIN_PASSWORD = 10;

/** Sign in / create account. Shown when the server requires an account, or on request when signing in is optional. */
export function LoginScreen() {
  const { login, register, registrationOpen, mode, closeLogin, status } = useAuth();
  const [role, setRole] = useState('user');           // which door: 'user' or 'admin'
  const [tab, setTab] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const isAdmin = role === 'admin';
  const creating = tab === 'register' && !isAdmin;       // administrators are created by the owner, never through public sign-up
  const canSubmit = !busy && email.trim() && password && (!creating || password.length >= MIN_PASSWORD);

  const submit = async (event) => {
    event.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setError('');
    try {
      if (creating) await register(email.trim(), password, displayName.trim());
      else await login(email.trim(), password, { requireAdmin: isAdmin });
    } catch (err) {
      setError(friendlyError(err));
      setBusy(false);
    }
  };

  const switchTab = (next) => { setTab(next); setError(''); };
  const switchRole = (next) => { setRole(next); setTab('login'); setError(''); };

  return (
    <div className="auth-screen" role="dialog" aria-modal="true" aria-labelledby="auth-title">
      <div className="auth-panel">
        <div className="auth-brand">VELTRIX <span>COMMAND</span></div>
        <div className="auth-roles" role="tablist" aria-label="Sign in as">
          <button type="button" role="tab" aria-selected={!isAdmin} className={!isAdmin ? 'active' : ''} onClick={() => switchRole('user')}>User</button>
          <button type="button" role="tab" aria-selected={isAdmin} className={isAdmin ? 'active' : ''} onClick={() => switchRole('admin')}>Admin</button>
        </div>
        <h1 id="auth-title" className="auth-title">{isAdmin ? 'Administrator sign in' : (creating ? 'Create your account' : 'Sign in')}</h1>
        <p className="auth-sub">
          {isAdmin
            ? 'For the platform owner: self-improvement, governance and the platform log.'
            : (creating
              ? 'Your agents, tasks, files and memory belong to you alone.'
              : 'Welcome back. Your agents and their work are waiting.')}
        </p>

        {registrationOpen && !isAdmin && (
          <div className="auth-tabs" role="tablist">
            <button type="button" role="tab" aria-selected={!creating} className={!creating ? 'active' : ''} onClick={() => switchTab('login')}>Sign in</button>
            <button type="button" role="tab" aria-selected={creating} className={creating ? 'active' : ''} onClick={() => switchTab('register')}>Create account</button>
          </div>
        )}

        <form className="auth-form" onSubmit={submit} noValidate>
          {creating && (
            <div className="auth-field">
              <label htmlFor="auth-name">Name <em>(optional)</em></label>
              <input id="auth-name" type="text" value={displayName} maxLength={80} autoComplete="name" onChange={(e) => setDisplayName(e.target.value)} />
            </div>
          )}
          <div className="auth-field">
            <label htmlFor="auth-email">Email</label>
            <input id="auth-email" type="email" value={email} maxLength={254} autoComplete="email" autoFocus required onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div className="auth-field">
            <label htmlFor="auth-password">Password</label>
            <div className="auth-password">
              <input
                id="auth-password"
                type={showPassword ? 'text' : 'password'}
                value={password}
                maxLength={256}
                autoComplete={creating ? 'new-password' : 'current-password'}
                aria-describedby={creating ? 'auth-password-hint' : undefined}
                required
                onChange={(e) => setPassword(e.target.value)}
              />
              <button type="button" className="auth-reveal" onClick={() => setShowPassword((v) => !v)} aria-pressed={showPassword}>
                {showPassword ? 'Hide' : 'Show'}
              </button>
            </div>
            {creating && (
              <small id="auth-password-hint" className={password && password.length < MIN_PASSWORD ? 'auth-hint warn' : 'auth-hint'}>
                At least {MIN_PASSWORD} characters. A short phrase of several words works well.
              </small>
            )}
          </div>

          {error && <div className="auth-error" role="alert">{error}</div>}

          <button type="submit" className="auth-submit" disabled={!canSubmit}>
            {busy ? 'Please wait…' : (creating ? 'Create account' : 'Sign in')}
          </button>
        </form>

        {!registrationOpen && !isAdmin && <p className="auth-note">Sign-up is closed on this server. Ask the owner for an account.</p>}
        {mode === 'optional' && status !== 'anonymous' && (
          <button type="button" className="auth-skip" onClick={closeLogin}>Continue without signing in</button>
        )}
      </div>
    </div>
  );
}
