import { describe, expect, it } from 'vitest';
import { MAX_RUNS, activeRunOf, initialRunState, latestRunOf, pipelineStageOf, runReducer } from './runReducer';

const ev = (run_id, seq, type, extra = {}) => ({ run_id, seq, type, ts: '2026-11-08T10:00:00.000Z', ...extra });
const feed = (events, state = initialRunState) => events.reduce((s, event) => runReducer(s, { type: 'event', event }), state);

describe('runReducer', () => {
  it('folds a full run: stages, handoff, a tool and the finish', () => {
    const s = feed([
      ev('r1', 1, 'run.started', { agent: 'maya', summary: 'check gpu' }),
      ev('r1', 2, 'stage.entered', { stage: 'classify', label: 'Understanding the request' }),
      ev('r1', 3, 'agent.handoff', { from: 'maya', to: 'byte', reason: 'specialist' }),
      ev('r1', 4, 'tool.started', { call_id: 'c1', tool: 'vram_quantization_analyzer', label: 'GPU / VRAM check', agent: 'byte', kind: 'read', input_summary: 'check gpu' }),
      ev('r1', 5, 'tool.progress', { call_id: 'c1', message: 'Reading GPU state', step: 1, total: 2 }),
      ev('r1', 6, 'tool.finished', { call_id: 'c1', tool: 'vram_quantization_analyzer', status: 'ok', duration_ms: 120, summary: '1 item' }),
      ev('r1', 7, 'run.finished', { outcome: 'ok', agent: 'byte', duration_ms: 900 }),
    ]);
    const run = s.runs.r1;
    expect(run).toMatchObject({ status: 'ok', agent: 'byte', summary: 'check gpu', durationMs: 900, stage: null });
    expect(run.handoffs).toEqual([{ from: 'maya', to: 'byte', reason: 'specialist', seq: 3 }]);
    expect(run.tools).toHaveLength(1);
    expect(run.tools[0]).toMatchObject({ tool: 'vram_quantization_analyzer', status: 'ok', durationMs: 120, progress: null, summary: '1 item' });
    expect(latestRunOf(s).id).toBe('r1');
    expect(activeRunOf(s)).toBeNull();
  });

  it('keeps a tool running (with its progress) until it reports finished', () => {
    const s = feed([
      ev('r1', 1, 'run.started', {}),
      ev('r1', 2, 'tool.started', { call_id: 'c1', tool: 'web_search', label: 'Web search' }),
      ev('r1', 3, 'tool.progress', { call_id: 'c1', message: 'Searching the web' }),
    ]);
    expect(s.runs.r1.tools[0]).toMatchObject({ status: 'running', progress: { message: 'Searching the web', step: null, total: null } });
    expect(activeRunOf(s).id).toBe('r1');
    expect(pipelineStageOf(activeRunOf(s))).toBe(5);
  });

  it('maps the live run to console pipeline stages', () => {
    const base = feed([ev('r1', 1, 'run.started', {}), ev('r1', 2, 'stage.entered', { stage: 'classify', label: 'x' })]);
    expect(pipelineStageOf(base.runs.r1)).toBe(3);
    const routed = feed([ev('r1', 3, 'agent.handoff', { from: 'maya', to: 'byte' })], base);
    expect(pipelineStageOf(routed.runs.r1)).toBe(4);
    expect(pipelineStageOf(null)).toBeNull();
  });

  it('ignores duplicates and replays (by sequence number) and heartbeats', () => {
    const e1 = ev('r1', 1, 'run.started', { summary: 'a' });
    const e2 = ev('r1', 2, 'tool.started', { call_id: 'c1', tool: 't', label: 'T' });
    const s = feed([e1, e2, e2, e1, { type: 'heartbeat' }]);
    expect(s.runs.r1.tools).toHaveLength(1);
    expect(s.order).toEqual(['r1']);
  });

  it('shows a tool that finished without a recorded start (late join), without inventing details', () => {
    const s = feed([ev('r1', 5, 'tool.finished', { call_id: 'cX', tool: 'web_search', label: 'Web search', status: 'ok', duration_ms: 40, summary: '3 results' })]);
    expect(s.runs.r1.tools[0]).toMatchObject({ callId: 'cX', status: 'ok', inputSummary: '', summary: '3 results' });
  });

  it('never leaves a tool "running" after its run has ended', () => {
    const s = feed([
      ev('r1', 1, 'run.started', {}),
      ev('r1', 2, 'tool.started', { call_id: 'c1', tool: 't', label: 'T' }),
      ev('r1', 3, 'run.finished', { outcome: 'error', agent: 'maya', duration_ms: 5 }),
    ]);
    expect(s.runs.r1.status).toBe('error');
    expect(s.runs.r1.tools[0].status).toBe('error');
  });

  it('shows unavailable and blocked tools as exactly that', () => {
    const s = feed([
      ev('r1', 1, 'tool.started', { call_id: 'a', tool: 'fact_checker', label: 'Fact checker' }),
      ev('r1', 2, 'tool.finished', { call_id: 'a', tool: 'fact_checker', status: 'unavailable', summary: 'Needs retrieval', duration_ms: 1 }),
      ev('r1', 3, 'tool.started', { call_id: 'b', tool: 'security_jail_checker', label: 'Path jail check' }),
      ev('r1', 4, 'tool.finished', { call_id: 'b', tool: 'security_jail_checker', status: 'blocked', summary: 'outside', duration_ms: 1 }),
    ]);
    expect(s.runs.r1.tools.map((t) => t.status)).toEqual(['unavailable', 'blocked']);
  });

  it('keeps only the most recent runs', () => {
    let s = initialRunState;
    for (let i = 0; i < MAX_RUNS + 5; i += 1) s = feed([ev(`r${i}`, 1, 'run.started', {})], s);
    expect(s.order).toHaveLength(MAX_RUNS);
    expect(s.runs.r0).toBeUndefined();
    expect(s.runs[`r${MAX_RUNS + 4}`]).toBeDefined();
  });

  it('ignores malformed events and resets', () => {
    expect(feed([null, {}, { type: 'run.started' }])).toEqual(initialRunState);
    const s = feed([ev('r1', 1, 'run.started', {})]);
    expect(runReducer(s, { type: 'reset' })).toEqual(initialRunState);
  });
});
