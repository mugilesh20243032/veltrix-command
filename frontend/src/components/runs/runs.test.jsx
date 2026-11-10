import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { RunEventsProvider } from '../../hooks/useRunEvents';
import { CatalogProvider } from '../../context/CatalogContext';
import { RunProgressPopup } from './RunProgressPopup';
import { RunSummary } from './RunSummary';
import { ToolCard } from './ToolCard';
import { AgentFilters } from '../agents/AgentFilters';

const CATALOG = {
  agents: [{ key: 'maya', name: 'Maya', department: 'Central Operations', presentation: {} },
    { key: 'byte', name: 'Byte', department: 'AI / Technology', presentation: {} }],
  departments: [{ name: 'Central Operations', color: '#ff2d95' }, { name: 'AI / Technology', color: '#fcee09' }],
  tools: [],
};

/** A fake run socket the test can push events through. */
function makeSocket() {
  const handlers = {};
  const factory = (h) => { Object.assign(handlers, h); return { close: vi.fn() }; };
  let seq = {};
  const push = (run_id, type, extra = {}) => act(() => {
    seq[run_id] = (seq[run_id] || 0) + 1;
    handlers.onEvent({ run_id, seq: seq[run_id], type, ts: new Date().toISOString(), ...extra });
  });
  return { factory, push, open: () => act(() => handlers.onOpen && handlers.onOpen()) };
}

function setup(ui, socket) {
  return render(
    <CatalogProvider initial={CATALOG}>
      <RunEventsProvider socketFactory={socket.factory}>{ui}</RunEventsProvider>
    </CatalogProvider>,
  );
}

describe('ToolCard', () => {
  const base = { callId: 'c', tool: 'web_search', label: 'Web search', agent: 'echo', kind: 'read', inputSummary: 'latest gpu news', progress: null, startedAt: null };

  it('shows a running tool with its live progress message', () => {
    render(<ToolCard tool={{ ...base, status: 'running', summary: '', durationMs: null, progress: { message: 'Searching the web', step: null, total: null } }} />);
    expect(screen.getByText('RUNNING')).toBeInTheDocument();
    expect(screen.getByText('Searching the web')).toBeInTheDocument();
    expect(screen.getByRole('progressbar')).toBeInTheDocument();
  });

  it('shows measured progress when the tool reports steps', () => {
    render(<ToolCard tool={{ ...base, status: 'running', summary: '', durationMs: null, progress: { message: 'Reading', step: 1, total: 4 } }} />);
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '25');
  });

  it('shows a finished tool with its duration and real summary', () => {
    render(<ToolCard tool={{ ...base, status: 'ok', summary: '5 results', durationMs: 1840 }} />);
    expect(screen.getByText('DONE')).toBeInTheDocument();
    expect(screen.getByText('5 results')).toBeInTheDocument();
    expect(screen.getByText('1.8s')).toBeInTheDocument();
    expect(screen.queryByRole('progressbar')).toBeNull();
  });

  it('says plainly when a tool is unavailable and why', () => {
    render(<ToolCard tool={{ ...base, tool: 'fact_checker', label: 'Fact checker', status: 'unavailable', summary: 'Needs retrieval plus a comparison step.', durationMs: 2 }} />);
    expect(screen.getByText('UNAVAILABLE')).toBeInTheDocument();
    expect(screen.getByText(/Needs retrieval/)).toBeInTheDocument();
  });

  it('shows failures and blocked actions, and flags write tools', () => {
    const { rerender } = render(<ToolCard tool={{ ...base, status: 'error', summary: 'search backend down', durationMs: 5 }} />);
    expect(screen.getByText('FAILED')).toBeInTheDocument();
    rerender(<ToolCard tool={{ ...base, kind: 'write', status: 'blocked', summary: 'outside the jail', durationMs: 5 }} />);
    expect(screen.getByText('BLOCKED')).toBeInTheDocument();
    expect(screen.getByText('WRITE')).toBeInTheDocument();
  });

  it('reveals the input on demand', () => {
    render(<ToolCard tool={{ ...base, status: 'ok', summary: 'x', durationMs: 5 }} />);
    expect(screen.queryByText('latest gpu news')).toBeNull();
    fireEvent.click(screen.getByText('DETAILS'));
    expect(screen.getByText('latest gpu news')).toBeInTheDocument();
  });
});

describe('RunProgressPopup', () => {
  it('stays hidden until a run starts', () => {
    const socket = makeSocket();
    setup(<RunProgressPopup />, socket);
    expect(screen.queryByRole('status', { name: 'Agent progress' })).toBeNull();
  });

  it('follows a run: working, the handoff trail, the tool in flight, then the outcome, then goes away', async () => {
    const socket = makeSocket();
    setup(<RunProgressPopup lingerMs={150} />, socket);

    socket.push('r1', 'run.started', { agent: 'maya', summary: 'check the gpu' });
    expect(screen.getByRole('status', { name: 'Agent progress' })).toBeInTheDocument();
    expect(screen.getByText('WORKING')).toBeInTheDocument();

    socket.push('r1', 'stage.entered', { stage: 'classify', label: 'Understanding the request' });
    expect(screen.getByText('Understanding the request')).toBeInTheDocument();

    socket.push('r1', 'agent.handoff', { from: 'maya', to: 'byte', reason: 'specialist' });
    expect(screen.getByLabelText('Handoff trail')).toHaveTextContent('Maya');
    expect(screen.getByLabelText('Handoff trail')).toHaveTextContent('Byte');

    socket.push('r1', 'tool.started', { call_id: 'c1', tool: 'vram_quantization_analyzer', label: 'GPU / VRAM check', agent: 'byte', kind: 'read', input_summary: 'check the gpu' });
    expect(screen.getByText('GPU / VRAM check…')).toBeInTheDocument();
    expect(screen.getByText('RUNNING')).toBeInTheDocument();

    socket.push('r1', 'tool.finished', { call_id: 'c1', tool: 'vram_quantization_analyzer', label: 'GPU / VRAM check', status: 'ok', duration_ms: 90, summary: '' });
    socket.push('r1', 'run.finished', { outcome: 'ok', agent: 'byte', duration_ms: 1500 });
    expect(screen.getByText('COMPLETE')).toBeInTheDocument();
    expect(screen.getByText('1 tool used')).toBeInTheDocument();

    await waitFor(() => expect(screen.queryByRole('status', { name: 'Agent progress' })).toBeNull(), { timeout: 3000 });
  });

  it('reports an unavailable tool as not completing, not as success', () => {
    const socket = makeSocket();
    setup(<RunProgressPopup lingerMs={5000} />, socket);
    socket.push('r2', 'run.started', { agent: 'shield' });
    socket.push('r2', 'tool.started', { call_id: 'c1', tool: 'cyber_vulnerability_scanner', label: 'Vulnerability scan', agent: 'shield', kind: 'read' });
    socket.push('r2', 'tool.finished', { call_id: 'c1', tool: 'cyber_vulnerability_scanner', label: 'Vulnerability scan', status: 'unavailable', duration_ms: 1, summary: 'Needs pip-audit' });
    socket.push('r2', 'run.finished', { outcome: 'ok', agent: 'shield', duration_ms: 400 });
    expect(screen.getByText(/1 tool used · 1 did not complete/)).toBeInTheDocument();
    expect(screen.getByText('UNAVAILABLE')).toBeInTheDocument();
  });

  it('says so when a run answered without tools, and when it failed', () => {
    const socket = makeSocket();
    setup(<RunProgressPopup lingerMs={5000} />, socket);
    socket.push('r3', 'run.started', { agent: 'maya' });
    socket.push('r3', 'run.finished', { outcome: 'ok', agent: 'maya', duration_ms: 300 });
    expect(screen.getByText('Answered without using any tools.')).toBeInTheDocument();
    socket.push('r4', 'run.started', { agent: 'maya' });
    socket.push('r4', 'run.finished', { outcome: 'error', agent: 'maya', duration_ms: 300 });
    expect(screen.getByText('ENDED WITH AN ERROR')).toBeInTheDocument();
  });

  it('can be collapsed and expanded', () => {
    const socket = makeSocket();
    setup(<RunProgressPopup />, socket);
    socket.push('r1', 'run.started', { agent: 'maya' });
    socket.push('r1', 'stage.entered', { stage: 'classify', label: 'Understanding the request' });
    fireEvent.click(screen.getByRole('button', { name: 'Collapse progress' }));
    expect(screen.queryByText('Understanding the request')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Expand progress' }));
    expect(screen.getByText('Understanding the request')).toBeInTheDocument();
  });

  it('omits the tool list in compact mode (the conversation already shows it)', () => {
    const socket = makeSocket();
    setup(<RunProgressPopup compact />, socket);
    socket.push('r1', 'run.started', { agent: 'maya' });
    socket.push('r1', 'tool.started', { call_id: 'c1', tool: 'web_search', label: 'Web search', agent: 'maya', kind: 'read' });
    expect(screen.queryByLabelText('Tool activity')).toBeNull();
    expect(screen.getByText('Web search…')).toBeInTheDocument();
  });
});

describe('RunSummary', () => {
  it('is collapsed by default and lists the tools a finished reply used', () => {
    const socket = makeSocket();
    setup(<RunSummary runId="r1" />, socket);
    expect(screen.queryByText(/USED/)).toBeNull();      // unknown run: nothing
    socket.push('r1', 'run.started', { agent: 'echo' });
    socket.push('r1', 'tool.started', { call_id: 'c1', tool: 'web_search', label: 'Web search', agent: 'echo', kind: 'read', input_summary: 'news' });
    socket.push('r1', 'tool.finished', { call_id: 'c1', tool: 'web_search', label: 'Web search', status: 'ok', duration_ms: 800, summary: '4 results' });
    socket.push('r1', 'run.finished', { outcome: 'ok', agent: 'echo', duration_ms: 2100 });
    expect(screen.getByText(/USED 1 TOOL/)).toBeInTheDocument();
    expect(screen.queryByText('4 results')).toBeNull();
    fireEvent.click(screen.getByText(/USED 1 TOOL/));
    expect(screen.getByText('4 results')).toBeInTheDocument();
  });

  it('warns when a tool did not complete', () => {
    const socket = makeSocket();
    setup(<RunSummary runId="r1" />, socket);
    socket.push('r1', 'run.started', { agent: 'dev' });
    socket.push('r1', 'tool.started', { call_id: 'c1', tool: 'system_shell', label: 'Shell', agent: 'dev', kind: 'destructive' });
    socket.push('r1', 'tool.finished', { call_id: 'c1', tool: 'system_shell', label: 'Shell', status: 'unavailable', duration_ms: 1, summary: 'Commands are only validated' });
    socket.push('r1', 'run.finished', { outcome: 'ok', agent: 'dev', duration_ms: 100 });
    expect(screen.getByText('1 DID NOT COMPLETE')).toBeInTheDocument();
  });
});

describe('AgentFilters', () => {
  it('builds the department pills from the catalog, with counts from the agents', () => {
    render(
      <CatalogProvider initial={CATALOG}>
        <AgentFilters selectedDept="ALL" onSelectDept={() => {}}
          agents={[{ department: 'AI / Technology' }, { department: 'AI / Technology' }, { department: 'Central Operations' }]} />
      </CatalogProvider>,
    );
    expect(screen.getByRole('button', { name: /All\s*3/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /AI \/ Technology\s*2/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Central Operations\s*1/ })).toBeInTheDocument();
  });

  it('marks only departments whose verification passed, and explains the others in the tooltip', () => {
    const catalog = {
      ...CATALOG,
      departments: [
        { name: 'Central Operations', color: '#ff2d95', verified: true, verification: { verified: true, state: 'verified', passed: 9, failed: 1, success_rate: 0.9, model: 'qwen2.5:3b' } },
        { name: 'AI / Technology', color: '#fcee09', verified: false, verification: { verified: false, state: 'stale', detail: 'changed' } },
      ],
    };
    render(
      <CatalogProvider initial={catalog}>
        <AgentFilters selectedDept="ALL" onSelectDept={() => {}} agents={[{ department: 'AI / Technology' }, { department: 'Central Operations' }]} />
      </CatalogProvider>,
    );
    expect(screen.getByTestId('verified-Central Operations')).toBeInTheDocument();
    expect(screen.queryByTestId('verified-AI / Technology')).toBeNull();
    expect(screen.getByRole('button', { name: /Central Operations/ })).toHaveAttribute('title', 'Verified: 9 of 10 tasks passed (90%) with qwen2.5:3b');
    expect(screen.getByRole('button', { name: /AI \/ Technology/ })).toHaveAttribute('title', 'Not verified: agents, tools or the model changed since the last check');
  });

  it('falls back to the departments present in the agents list before the catalog loads', () => {
    render(<AgentFilters selectedDept="ALL" onSelectDept={() => {}} agents={[{ department: 'Creative' }]} />);
    expect(screen.getByRole('button', { name: /Creative\s*1/ })).toBeInTheDocument();
  });
});
