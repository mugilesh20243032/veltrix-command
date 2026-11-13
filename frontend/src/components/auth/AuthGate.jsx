import React, { Fragment } from 'react';
import { useAuth } from '../../context/AuthContext';
import { LoginScreen } from './LoginScreen';

/**
 * Shows the app only to someone allowed to use it. Everything inside is remounted when the person changes, so no
 * tasks, runs or conversation from one account can linger on screen after another signs in.
 */
export function AuthGate({ children }) {
  const { status, user, loginOpen } = useAuth();
  if (status === 'loading') {
    return <div className="auth-screen auth-loading" role="status">Checking your session…</div>;
  }
  if (status === 'anonymous' || loginOpen) return <LoginScreen />;
  return <Fragment key={user ? user.id : 'guest'}>{children}</Fragment>;
}

/** Who is signed in, with a way out. Renders nothing on a local install where nobody logs in. */
export function UserChip() {
  const { status, user, mode, logout, openLogin } = useAuth();
  if (status === 'signed_in' && user) {
    const label = user.display_name || user.email;
    return (
      <div className="user-chip" title={user.email}>
        <span className="user-chip-name">{label}</span>
        {user.plan === 'owner' && <span className="user-chip-plan">OWNER</span>}
        <button type="button" className="topbar-btn" onClick={logout}><span>Sign out</span></button>
      </div>
    );
  }
  if (status === 'guest' && mode === 'optional') {
    return <button type="button" className="topbar-btn" onClick={openLogin}><span>Sign in</span></button>;
  }
  return null;
}
