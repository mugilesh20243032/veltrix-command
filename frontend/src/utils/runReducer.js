/**
 * Turns the backend's run events into UI state. Pure and order-tolerant: it never invents anything, it only
 * folds what the server said. A tool is "running" only between its tool.started and tool.finished.
 *
 *   state = { runs: { [runId]: Run }, order: [runId, ...oldest first] }
 *   Run   = { id, agent, summary, status: 'running'|'ok'|'error', stage, tools[], handoffs[], startedAt,
 *             durationMs, lastSeq }
 *   Tool  = { callId, tool, label, agent, kind, inputSummary, startedAt, status: 'running'|'ok'|'error'|'unavailable'|
 *             'blocked'|'degraded', summary, durationMs, progress: {message, step, total} | null }
 */
export const MAX_RUNS = 30;

export const initialRunState = { runs: {}, order: [] };

const newRun = (id) => ({
  id, agent: 'maya', summary: '', status: 'running', stage: null, tools: [], handoffs: [],
  startedAt: null, durationMs: null, lastSeq: 0,
});

function applyToRun(run, e) {
  switch (e.type) {
    case 'run.started':
      return { ...run, agent: e.agent || run.agent, summary: e.summary || '', startedAt: e.ts, status: 'running' };
    case 'stage.entered':
      return { ...run, stage: { stage: e.stage, label: e.label } };
    case 'agent.handoff':
      return { ...run, handoffs: [...run.handoffs, { from: e.from, to: e.to, reason: e.reason, seq: e.seq }], agent: e.to };
    case 'tool.started': {
      if (run.tools.some((t) => t.callId === e.call_id)) return run;
      return {
        ...run,
        tools: [...run.tools, {
          callId: e.call_id, tool: e.tool, label: e.label || e.tool, agent: e.agent, kind: e.kind || 'read',
          inputSummary: e.input_summary || '', status: 'running', summary: '', durationMs: null, progress: null,
          startedAt: e.ts,
        }],
      };
    }
    case 'tool.progress':
      return {
        ...run,
        tools: run.tools.map((t) => (t.callId === e.call_id && t.status === 'running'
          ? { ...t, progress: { message: e.message || '', step: e.step ?? null, total: e.total ?? null } } : t)),
      };
    case 'tool.finished': {
      const exists = run.tools.some((t) => t.callId === e.call_id);
      const done = { status: e.status || 'ok', summary: e.summary || '', durationMs: e.duration_ms ?? null, progress: null };
      if (!exists) {
        // finished arrived without a start (a late join): still show it, honestly.
        return { ...run, tools: [...run.tools, { callId: e.call_id, tool: e.tool, label: e.label || e.tool, agent: e.agent,
          kind: 'read', inputSummary: '', startedAt: null, ...done }] };
      }
      return { ...run, tools: run.tools.map((t) => (t.callId === e.call_id ? { ...t, ...done } : t)) };
    }
    case 'run.finished':
      return {
        ...run,
        status: e.outcome === 'ok' ? 'ok' : 'error',
        agent: e.agent || run.agent,
        durationMs: e.duration_ms ?? null,
        stage: null,
        // a tool still marked running when the run ended can no longer be running
        tools: run.tools.map((t) => (t.status === 'running' ? { ...t, status: 'error', summary: 'Run ended before this tool reported.' } : t)),
      };
    default:
      return run;
  }
}

export function runReducer(state, action) {
  if (action.type === 'reset') return initialRunState;
  if (action.type !== 'event') return state;
  const e = action.event;
  if (!e || !e.run_id || !e.type || e.type === 'heartbeat') return state;
  const previous = state.runs[e.run_id];
  if (previous && typeof e.seq === 'number' && e.seq <= previous.lastSeq) return state;   // duplicate / replayed
  const base = previous || newRun(e.run_id);
  const next = { ...applyToRun(base, e), lastSeq: typeof e.seq === 'number' ? e.seq : base.lastSeq };
  const runs = { ...state.runs, [e.run_id]: next };
  let order = previous ? state.order : [...state.order, e.run_id];
  if (order.length > MAX_RUNS) {
    const dropped = order.slice(0, order.length - MAX_RUNS);
    dropped.forEach((id) => delete runs[id]);
    order = order.slice(-MAX_RUNS);
  }
  return { runs, order };
}

/** The run to show live: the newest one still running, otherwise null. */
export function activeRunOf(state) {
  for (let i = state.order.length - 1; i >= 0; i -= 1) {
    const run = state.runs[state.order[i]];
    if (run && run.status === 'running') return run;
  }
  return null;
}

export const latestRunOf = (state) => (state.order.length ? state.runs[state.order[state.order.length - 1]] : null);

/** Which of the console's pipeline stages (3 Reasoning, 4 Router, 5 Tools) the live run is in. */
export function pipelineStageOf(run) {
  if (!run || run.status !== 'running') return null;
  if (run.tools.some((t) => t.status === 'running')) return 5;
  if (run.handoffs.length > 0 || run.stage?.stage === 'execute') return 4;
  return 3;
}

export const TOOL_STATUS_LABEL = {
  running: 'RUNNING', ok: 'DONE', error: 'FAILED', unavailable: 'UNAVAILABLE', blocked: 'BLOCKED', degraded: 'PARTIAL',
  needs_input: 'NEEDS INPUT', approval_required: 'AWAITING APPROVAL',
};

/** Tool states that mean the tool did not do its job (shown as a warning on the reply). */
export const NOT_COMPLETED = ['error', 'unavailable', 'blocked', 'needs_input', 'approval_required'];
