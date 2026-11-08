import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react';
import { ApprovalModal } from './ApprovalModal';
import { ToolCard } from './ToolCard';
import { NOT_COMPLETED, TOOL_STATUS_LABEL } from '../../utils/runReducer';

const APPROVALS = [
  { tool: 'test_runner', label: 'Test runner', kind: 'write', prompt: "Run the project's tests. This executes the project's code on this machine.", preview: 'Test runner: run the tests in proj/' },
  { tool: 'context_reset', label: 'Context reset', kind: 'destructive', prompt: "Clear this conversation's memory. It cannot be undone.", preview: '' },
];

describe('ApprovalModal', () => {
  it('renders nothing when nothing is waiting', () => {
    const { container } = render(<ApprovalModal pending={null} onResolve={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('says what each tool will do, that nothing has run, and warns about irreversible actions', () => {
    render(<ApprovalModal pending={{ query: 'x', approvals: APPROVALS }} onResolve={() => {}} />);
    expect(screen.getByRole('alertdialog', { name: 'Approval needed' })).toBeInTheDocument();
    expect(screen.getByText(/has/i)).toBeInTheDocument();
    expect(screen.getByTestId('approval-test_runner')).toHaveTextContent("executes the project's code");
    expect(screen.getByTestId('approval-test_runner')).toHaveTextContent('run the tests in proj/');
    expect(screen.getByTestId('approval-context_reset')).toHaveTextContent('cannot be undone');
    expect(screen.getByRole('button', { name: 'Approve all and run' })).toBeInTheDocument();
  });

  it('reports the decision: approve or deny', () => {
    const onResolve = vi.fn();
    const { rerender } = render(<ApprovalModal pending={{ query: 'x', approvals: [APPROVALS[0]] }} onResolve={onResolve} />);
    fireEvent.click(screen.getByRole('button', { name: 'Approve and run' }));
    expect(onResolve).toHaveBeenLastCalledWith(true);
    rerender(<ApprovalModal pending={{ query: 'x', approvals: [APPROVALS[0]] }} onResolve={onResolve} />);
    fireEvent.click(screen.getByRole('button', { name: 'Deny' }));
    expect(onResolve).toHaveBeenLastCalledWith(false);
  });
});

describe('tool states for the new statuses', () => {
  const base = { callId: 'c', tool: 'test_runner', label: 'Test runner', agent: 'testy', kind: 'write', inputSummary: 'x', progress: null, startedAt: null, durationMs: 3 };

  it('shows a tool awaiting approval and one that needs input as exactly that', () => {
    const { rerender } = render(<ToolCard tool={{ ...base, status: 'approval_required', summary: 'Run the tests.' }} />);
    expect(screen.getByText('AWAITING APPROVAL')).toBeInTheDocument();
    rerender(<ToolCard tool={{ ...base, status: 'needs_input', summary: 'Name a folder in the workspace.' }} />);
    expect(screen.getByText('NEEDS INPUT')).toBeInTheDocument();
    expect(screen.getByText('Name a folder in the workspace.')).toBeInTheDocument();
  });

  it('counts them as not completed', () => {
    ['error', 'unavailable', 'blocked', 'needs_input', 'approval_required'].forEach((s) => expect(NOT_COMPLETED).toContain(s));
    expect(NOT_COMPLETED).not.toContain('ok');
    Object.keys(TOOL_STATUS_LABEL).forEach((s) => expect(TOOL_STATUS_LABEL[s]).toBeTruthy());
  });
});

// ── the real hook: ask, then re-send with approval ──────────────────────────────

vi.mock('../../services/api', () => ({
  api: { converse: vi.fn(), setConnectedAgent: vi.fn(), resetSession: vi.fn(), synthesizeSpeech: vi.fn() },
  API_BASE: '',
}));

describe('useVoice approval flow', () => {
  it('asks when a reply needs approval, re-sends the same request approved, and never duplicates the user message', async () => {
    const { api } = await import('../../services/api');
    const { useVoice } = await import('../../hooks/useVoice');
    api.converse
      .mockResolvedValueOnce({ message: 'I need your approval to run the tests.', routed_to: 'testy', tools_ran: [], approvals_required: [APPROVALS[0]], run_id: 'r1' })
      .mockResolvedValueOnce({ message: 'Done: 1 passed.', routed_to: 'testy', tools_ran: ['test_runner'], approvals_required: [], run_id: 'r2' });

    const { result } = renderHook(() => useVoice({}));
    await act(async () => { await result.current.handleProcessInput('run the tests in proj/'); });
    await waitFor(() => expect(result.current.pendingApproval).not.toBeNull());
    expect(result.current.pendingApproval.approvals[0].tool).toBe('test_runner');
    expect(api.converse.mock.calls[0][5]).toBeUndefined();                     // first call carries no approvals

    await act(async () => { await result.current.resolveApproval(true); });
    expect(api.converse).toHaveBeenCalledTimes(2);
    const [message, , , , , approved] = api.converse.mock.calls[1];
    expect(message).toBe('run the tests in proj/');
    expect(approved).toEqual(['test_runner']);
    expect(result.current.pendingApproval).toBeNull();

    const texts = result.current.messages.map((m) => `${m.role}:${m.text}`);
    expect(texts.filter((t) => t.startsWith('user:'))).toEqual(['user:run the tests in proj/']);   // asked once, not twice
    expect(texts).toContain('system:Approved: Test runner');
    expect(texts.some((t) => t.includes('Done: 1 passed.'))).toBe(true);
  });

  it('denying runs nothing and says so', async () => {
    const { api } = await import('../../services/api');
    const { useVoice } = await import('../../hooks/useVoice');
    api.converse.mockReset();
    api.converse.mockResolvedValueOnce({ message: 'Needs approval.', routed_to: 'testy', tools_ran: [], approvals_required: [APPROVALS[1]], run_id: 'r1' });
    const { result } = renderHook(() => useVoice({}));
    await act(async () => { await result.current.handleProcessInput('reset this conversation'); });
    await waitFor(() => expect(result.current.pendingApproval).not.toBeNull());
    await act(async () => { await result.current.resolveApproval(false); });
    expect(api.converse).toHaveBeenCalledTimes(1);                              // no second request
    expect(result.current.pendingApproval).toBeNull();
    expect(result.current.messages.map((m) => m.text)).toContain('Denied: Context reset. Nothing was run.');
  });
});
