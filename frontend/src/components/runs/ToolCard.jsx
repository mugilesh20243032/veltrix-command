import React, { useEffect, useState } from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import { TOOL_STATUS_LABEL } from '../../utils/runReducer';

const ICON = { running: '', ok: '✓', error: '✕', unavailable: '⊘', blocked: '!', degraded: '~', needs_input: '?', approval_required: '⏸' };

/** Re-renders on an interval while `active`, so running timers tick. */
export function useNow(active, intervalMs = 250) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return undefined;
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [active, intervalMs]);
  return now;
}

export function formatDuration(ms) {
  if (ms == null || Number.isNaN(ms)) return '';
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)}s`;
}

/** One tool call: running (animated), then done / failed / unavailable / blocked / partial. Says only what the backend said. */
export function ToolCard({ tool, compact = false }) {
  const reduce = useReducedMotion();
  const [open, setOpen] = useState(false);
  const running = tool.status === 'running';
  const now = useNow(running);
  const elapsed = running && tool.startedAt ? Math.max(0, now - Date.parse(tool.startedAt)) : tool.durationMs;
  const progress = tool.progress;
  const pct = progress && progress.total ? Math.min(100, Math.round(((progress.step || 0) / progress.total) * 100)) : null;
  const detail = tool.summary || (running && progress?.message) || '';
  const hasMore = Boolean(tool.inputSummary) && !compact;

  return (
    <motion.li
      layout={reduce ? false : 'position'}
      className={`tool-card status-${tool.status} kind-${tool.kind}`}
      data-testid={`tool-${tool.tool}`}
      data-status={tool.status}
      initial={reduce ? false : { opacity: 0, x: -14, scaleY: 0.85 }}
      animate={{ opacity: 1, x: 0, scaleY: 1 }}
      exit={reduce ? { opacity: 0 } : { opacity: 0, x: 14, transition: { duration: 0.2 } }}
      transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
    >
      <span className="tool-icon" aria-hidden="true">{running ? <i className="tool-spinner" /> : ICON[tool.status]}</span>
      <div className="tool-main">
        <div className="tool-row">
          <b className="tool-label">{tool.label}</b>
          {tool.kind !== 'read' && <span className={`tool-kind kind-${tool.kind}`}>{tool.kind.toUpperCase()}</span>}
          <span className="tool-state">{TOOL_STATUS_LABEL[tool.status] || tool.status.toUpperCase()}</span>
          {elapsed != null && <span className="tool-time">{formatDuration(elapsed)}</span>}
        </div>
        {running && (
          <div className="tool-progress" role="progressbar" aria-label={`${tool.label} progress`}
            aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct ?? undefined}>
            <i className={pct == null ? 'indeterminate' : ''} style={pct == null ? undefined : { width: `${pct}%` }} />
          </div>
        )}
        {detail && <p className="tool-detail">{detail}</p>}
        {hasMore && (
          <>
            <button type="button" className="tool-more" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
              {open ? 'HIDE DETAILS' : 'DETAILS'}
            </button>
            {open && (
              <dl className="tool-extra">
                <dt>Tool</dt><dd>{tool.tool}</dd>
                <dt>Agent</dt><dd>{tool.agent}</dd>
                <dt>Input</dt><dd>{tool.inputSummary}</dd>
              </dl>
            )}
          </>
        )}
      </div>
    </motion.li>
  );
}
