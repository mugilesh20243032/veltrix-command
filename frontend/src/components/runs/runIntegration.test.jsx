import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import { FxProvider } from '../../fx/FxContext';
import { CatalogProvider } from '../../context/CatalogContext';
import { RunEventsProvider } from '../../hooks/useRunEvents';
import { ConversationThread } from '../command/ConversationThread';
import { CommandCenter } from '../command/CommandCenter';
import { HandoffOverlay } from '../cyber/HandoffOverlay';

const CATALOG = { agents: [], departments: [], tools: [] };
const byte = { agent_key: 'byte', name: 'Byte', role: 'GPU Specialist', department: 'AI / Technology' };

function makeSocket() {
  const handlers = {};
  const seq = {};
  return {
    factory: (h) => { Object.assign(handlers, h); return { close: vi.fn() }; },
    push: (run_id, type, extra = {}) => act(() => {
      seq[run_id] = (seq[run_id] || 0) + 1;
      handlers.onEvent({ run_id, seq: seq[run_id], type, ts: new Date().toISOString(), ...extra });
    }),
  };
}

const withRuns = (socket, ui) => (
  <FxProvider><CatalogProvider initial={CATALOG}><RunEventsProvider socketFactory={socket.factory}>{ui}</RunEventsProvider></CatalogProvider></FxProvider>
);

describe('live tool activity in the conversation', () => {
  it('shows the running tool cards under the working indicator, then replaces them with a summary on the reply', () => {
    const socket = makeSocket();
    const live = (messages) => withRuns(socket, <ConversationThread messages={messages} voiceState="reasoning" agentName="Byte" agents={[byte]} />);
    const { rerender } = render(live([{ role: 'user', text: 'gpu?', runId: 'r1' }]));

    socket.push('r1', 'run.started', { agent: 'byte', summary: 'gpu?' });
    socket.push('r1', 'stage.entered', { stage: 'plan_tools', label: 'Choosing tools' });
    socket.push('r1', 'tool.started', { call_id: 'c1', tool: 'vram_quantization_analyzer', label: 'GPU / VRAM check', agent: 'byte', kind: 'read', input_summary: 'gpu?' });
    expect(screen.getByTestId('tool-vram_quantization_analyzer')).toHaveAttribute('data-status', 'running');
    expect(screen.getByText('Choosing tools')).toBeInTheDocument();      // the real stage replaces the guessed text

    socket.push('r1', 'tool.finished', { call_id: 'c1', tool: 'vram_quantization_analyzer', label: 'GPU / VRAM check', status: 'ok', duration_ms: 80, summary: '' });
    socket.push('r1', 'stage.entered', { stage: 'compose', label: 'Writing the answer' });
    expect(screen.getByText('Writing the answer')).toBeInTheDocument();     // the slow part is named once the tools are done
    socket.push('r1', 'run.finished', { outcome: 'ok', agent: 'byte', duration_ms: 700 });

    rerender(withRuns(socket, <ConversationThread messages={[{ role: 'user', text: 'gpu?', runId: 'r1' }, { role: 'assistant', agent: 'byte', text: 'Your GPU is fine.', runId: 'r1' }]} voiceState="idle" agentName="Byte" agents={[byte]} />));
    expect(screen.getByText(/USED 1 TOOL/)).toBeInTheDocument();
    expect(screen.queryByText('Choosing tools')).toBeNull();
  });
});

describe('pipeline rail follows the real run', () => {
  it('marks Tool Execution active while a tool runs, regardless of the voice hook guess', () => {
    const socket = makeSocket();
    const { container } = render(withRuns(socket, <CommandCenter connectedAgent="byte" agents={[byte]} voiceState="reasoning" pipelineStage={3} />));
    socket.push('r1', 'run.started', { agent: 'byte' });
    socket.push('r1', 'tool.started', { call_id: 'c1', tool: 'web_search', label: 'Web search', agent: 'byte', kind: 'read' });
    const active = container.querySelector('.step.active .step-name');
    expect(active?.textContent).toBe('Tool Execution');
  });
});

describe('HandoffOverlay driven by the real handoff event', () => {
  const wrap = (props) => <FxProvider><HandoffOverlay agents={[byte]} {...props} /></FxProvider>;

  it('shows the banner when the pipeline hands over, and not a second time when the connected agent catches up', async () => {
    window.localStorage.setItem('veltrix.fx', 'lite');
    const { rerender, container } = render(wrap({ connectedAgent: 'maya', handoff: null }));
    expect(container.querySelector('.handoff-overlay')).toBeNull();

    rerender(wrap({ connectedAgent: 'maya', handoff: { key: 'r1:3', from: 'maya', to: 'byte' } }));
    await waitFor(() => expect(container.querySelector('.handoff-overlay')).not.toBeNull());
    const first = container.querySelector('.handoff-overlay');

    rerender(wrap({ connectedAgent: 'byte', handoff: { key: 'r1:3', from: 'maya', to: 'byte' } }));   // reply lands
    expect(container.querySelector('.handoff-overlay')).toBe(first);          // same banner, not a new one
  });

  it('still reacts to a manual agent switch that has no run', async () => {
    window.localStorage.setItem('veltrix.fx', 'lite');
    const { rerender, container } = render(wrap({ connectedAgent: 'maya' }));
    rerender(wrap({ connectedAgent: 'byte' }));
    await waitFor(() => expect(container.querySelector('.handoff-overlay')).not.toBeNull());
  });

  it('is silent when effects are off', () => {
    window.localStorage.setItem('veltrix.fx', 'off');
    const { rerender, container } = render(wrap({ connectedAgent: 'maya' }));
    rerender(wrap({ connectedAgent: 'maya', handoff: { key: 'r1:3', from: 'maya', to: 'byte' } }));
    expect(container.querySelector('.handoff-overlay')).toBeNull();
  });
});
