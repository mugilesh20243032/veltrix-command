import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';

vi.mock('../../services/api', () => ({
  api: { getAuthMode: vi.fn(), me: vi.fn(), login: vi.fn(), register: vi.fn() },
}));
import { api } from '../../services/api';
import { AuthProvider, friendlyError } from '../../context/AuthContext';
import { AuthGate, UserChip } from './AuthGate';
import { UNAUTHORIZED_EVENT, getToken, setToken, clearToken } from '../../services/config';

const required = { mode: 'required', login_required: true, registration_open: true };
const user = { id: 'u-1', email: 'ada@example.com', display_name: 'Ada', plan: 'free' };

function Shell() {
  return (
    <AuthProvider>
      <AuthGate><div>the private app</div><UserChip /></AuthGate>
    </AuthProvider>
  );
}

const submitButton = (name) => screen.getByRole('button', { name, selector: 'button[type="submit"]' });

beforeEach(() => { clearToken(); vi.clearAllMocks(); });
afterEach(() => { clearToken(); });

describe('sign-in gate', () => {
  it('shows the app straight away when no login is needed', async () => {
    api.getAuthMode.mockResolvedValue({ mode: 'off', login_required: false, registration_open: true });
    render(<Shell />);
    expect(await screen.findByText('the private app')).toBeTruthy();
    expect(api.me).not.toHaveBeenCalled();
    expect(screen.queryByText('Sign out')).toBeNull();            // nobody is signed in on a local install
  });

  it('shows only the login screen when the server requires an account', async () => {
    api.getAuthMode.mockResolvedValue(required);
    render(<Shell />);
    expect(await screen.findByRole('dialog')).toBeTruthy();
    expect(screen.queryByText('the private app')).toBeNull();
  });

  it('signs in, stores the token and shows the app with the account on screen', async () => {
    api.getAuthMode.mockResolvedValue(required);
    api.login.mockResolvedValue({ access_token: 'tok-123', user });
    render(<Shell />);
    fireEvent.change(await screen.findByLabelText('Email'), { target: { value: 'ada@example.com' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'correct horse battery' } });
    fireEvent.click(submitButton('Sign in'));
    expect(await screen.findByText('the private app')).toBeTruthy();
    expect(api.login).toHaveBeenCalledWith('ada@example.com', 'correct horse battery');
    expect(getToken()).toBe('tok-123');
    expect(screen.getByText('Ada')).toBeTruthy();
  });

  it('shows the reason the server gave when sign-in fails, and keeps the user out', async () => {
    api.getAuthMode.mockResolvedValue(required);
    api.login.mockRejectedValue(new Error('API Error 401: {"detail":"Invalid email or password."}'));
    render(<Shell />);
    fireEvent.change(await screen.findByLabelText('Email'), { target: { value: 'ada@example.com' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong password' } });
    fireEvent.click(submitButton('Sign in'));
    expect((await screen.findByRole('alert')).textContent).toBe('Invalid email or password.');
    expect(screen.queryByText('the private app')).toBeNull();
    expect(getToken()).toBeNull();
  });

  it('creates an account only with a long enough password', async () => {
    api.getAuthMode.mockResolvedValue(required);
    api.register.mockResolvedValue({ access_token: 'tok-new', user });
    render(<Shell />);
    fireEvent.click(await screen.findByRole('tab', { name: 'Create account' }));
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'ada@example.com' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'short' } });
    const submit = submitButton('Create account');
    expect(submit.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'a much longer passphrase' } });
    expect(submit.disabled).toBe(false);
    fireEvent.click(submit);
    expect(await screen.findByText('the private app')).toBeTruthy();
    expect(api.register).toHaveBeenCalledWith('ada@example.com', 'a much longer passphrase', '');
  });

  it('offers no sign-up when registration is closed', async () => {
    api.getAuthMode.mockResolvedValue({ ...required, registration_open: false });
    render(<Shell />);
    await screen.findByRole('dialog');
    expect(screen.queryByRole('tab', { name: 'Create account' })).toBeNull();
    expect(screen.getByText(/Sign-up is closed/)).toBeTruthy();
  });

  it('resumes a stored session after a reload', async () => {
    setToken('stored');
    api.getAuthMode.mockResolvedValue(required);
    api.me.mockResolvedValue(user);
    render(<Shell />);
    expect(await screen.findByText('the private app')).toBeTruthy();
  });

  it('drops a stored token the server no longer accepts', async () => {
    setToken('stale');
    api.getAuthMode.mockResolvedValue(required);
    api.me.mockRejectedValue(new Error('API Error 401: expired'));
    render(<Shell />);
    expect(await screen.findByRole('dialog')).toBeTruthy();
    expect(getToken()).toBeNull();
  });

  it('returns to the login screen when any call is rejected as unauthorized', async () => {
    setToken('stored');
    api.getAuthMode.mockResolvedValue(required);
    api.me.mockResolvedValue(user);
    render(<Shell />);
    await screen.findByText('the private app');
    act(() => { window.dispatchEvent(new Event(UNAUTHORIZED_EVENT)); });
    expect(await screen.findByRole('dialog')).toBeTruthy();
    expect(screen.queryByText('the private app')).toBeNull();
  });

  it('signing out forgets the token and shows the login screen', async () => {
    setToken('stored');
    api.getAuthMode.mockResolvedValue(required);
    api.me.mockResolvedValue(user);
    render(<Shell />);
    fireEvent.click(await screen.findByText('Sign out'));
    expect(await screen.findByRole('dialog')).toBeTruthy();
    expect(getToken()).toBeNull();
  });

  it('lets a visitor skip sign-in on an optional (public demo) server', async () => {
    api.getAuthMode.mockResolvedValue({ mode: 'optional', login_required: false, registration_open: true });
    render(<Shell />);
    fireEvent.click(await screen.findByText('Sign in'));
    expect(await screen.findByRole('dialog')).toBeTruthy();
    fireEvent.click(screen.getByText('Continue without signing in'));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByText('the private app')).toBeTruthy();
  });
});

describe('admin sign-in', () => {
  const admin = { id: 'a-1', email: 'boss@example.com', display_name: 'Boss', plan: 'owner' };

  async function openAdminTab() {
    api.getAuthMode.mockResolvedValue(required);
    render(<Shell />);
    fireEvent.click(await screen.findByRole('tab', { name: 'Admin' }));
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'x@example.com' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'correct horse battery' } });
  }

  it('turns an ordinary account away on the Admin tab and stores no token', async () => {
    await openAdminTab();
    api.login.mockResolvedValue({ access_token: 'tok-user', user });
    fireEvent.click(submitButton('Sign in'));
    expect((await screen.findByRole('alert')).textContent).toMatch(/not an administrator/);
    expect(screen.queryByText('the private app')).toBeNull();
    expect(getToken()).toBeNull();
  });

  it('lets an administrator in and marks the account as owner', async () => {
    await openAdminTab();
    api.login.mockResolvedValue({ access_token: 'tok-admin', user: admin });
    fireEvent.click(submitButton('Sign in'));
    expect(await screen.findByText('the private app')).toBeTruthy();
    expect(getToken()).toBe('tok-admin');
    expect(screen.getByText('OWNER')).toBeTruthy();
  });

  it('never offers public sign-up on the Admin tab', async () => {
    api.getAuthMode.mockResolvedValue(required);
    render(<Shell />);
    fireEvent.click(await screen.findByRole('tab', { name: 'Admin' }));
    expect(screen.queryByRole('tab', { name: 'Create account' })).toBeNull();
    expect(screen.getByRole('heading', { name: 'Administrator sign in' })).toBeTruthy();
  });
});

describe('friendlyError', () => {
  it('unwraps the server message', () => {
    expect(friendlyError(new Error('API Error 409: {"detail":"An account with this email already exists."}'))).toBe('An account with this email already exists.');
    expect(friendlyError(new Error('API Error 422: {"detail":[{"msg":"Password is too short"}]}'))).toBe('Password is too short');
    expect(friendlyError(new TypeError('Failed to fetch'))).toMatch(/Cannot reach the server/);
  });
});
