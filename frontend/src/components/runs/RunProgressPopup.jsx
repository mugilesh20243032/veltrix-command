import { NOT_COMPLETED } from '../../utils/runReducer';
import React, { useEffect, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { useRunEvents } from '../../hooks/useRunEvents';
import { useCatalog } from '../../context/CatalogContext';
import { AgentAvatar } from '../cyber/AgentAvatar';
import { ToolActivity } from './ToolActivity';
import { formatDuration, useNow } from './ToolCard';

const LINGER_MS = 3800;

/**
 * Floating progress panel. Appears when a run starts, shows the agent working, the stage, the handoff trail and
 * the tools in flight, then confirms the outcome and slides away. Everything shown comes from run events.
 */
export function RunProgressPopup({ compact = false, lingerMs = LINGER_MS }) {
  const reduce = useReducedMotion();
  const { activeRun, latestRun } = useRunEvents();
  const { agents } = useCatalog();
  const [collapsed, setCollapsed] = useState(false);
  const [lingering, setLingering] = useState(null);

  // When a run ends, keep its outcome on screen for a moment.
  useEffect(() => {
    if (!latestRun || latestRun.status === 'running') return undefined;
    setLingering(latestRun.id);
    const t = setTimeout(() => setLingering((id) => (id === latestRun.id ? null : id)), lingerMs);
    return () => clearTimeout(t);
  }, [latestRun?.id, latestRun?.status, lingerMs]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = activeRun || (lingering && latestRun && latestRun.id === lingering ? latestRun : null);
  const running = Boolean(activeRun);
  const now = useNow(running);

  const name = (key) => agents.find((a) => a.key === key)?.name || (key ? key.charAt(0).toUpperCase() + key.slice(1) : '');
  const elapsed = run?.startedAt ? (running ? Math.max(0, now - Date.parse(run.startedAt)) : run.durationMs) : null;
  const trail = run ? [run.handoffs[0]?.from || null, ...run.handoffs.map((h) => h.to)].filter(Boolean) : [];
  const failed = run ? run.tools.filter((t) => NOT_COMPLETED.includes(t.status)).length : 0;
  const currentTool = run?.tools.filter((t) => t.status === 'running').slice(-1)[0];

  let headline = 'WORKING';
  if (run && !running) headline = run.status === 'ok' ? 'COMPLETE' : 'ENDED WITH AN ERROR';

  return (
    <AnimatePresence>
      {run && (
        <motion.aside
          key="run-popup"
          className={`run-popup ${running ? 'is-running' : `is-done outcome-${run.status}`} ${collapsed ? 'is-collapsed' : ''} ${compact ? 'is-compact' : ''}`}
          role="status"
          aria-live="polite"
          aria-label="Agent progress"
          initial={reduce ? { opacity: 0 } : { opacity: 0, y: 36, x: 24, scale: 0.94 }}
          animate={{ opacity: 1, y: 0, x: 0, scale: 1 }}
          exit={reduce ? { opacity: 0 } : { opacity: 0, y: 24, scale: 0.96, transition: { duration: 0.28 } }}
          transition={{ duration: 0.34, ease: [0.22, 1, 0.36, 1] }}
        >
          <span className="cp-bracket cp-bracket-tl" /><span className="cp-bracket cp-bracket-br" />
          <header className="run-popup-head">
            <AgentAvatar agent={run.agent || 'maya'} size={collapsed ? 28 : 40} active={running} />
            <div className="run-popup-title">
              <span className="run-popup-kicker">{headline}</span>
              <b>{name(run.agent)}</b>
            </div>
            {elapsed != null && <span className="run-popup-time">{formatDuration(elapsed)}</span>}
            <button type="button" className="run-popup-toggle" onClick={() => setCollapsed((v) => !v)}
              aria-label={collapsed ? 'Expand progress' : 'Collapse progress'} aria-expanded={!collapsed}>
              {collapsed ? '▴' : '▾'}
            </button>
          </header>

          {!collapsed && (
            <div className="run-popup-body">
              {trail.length > 1 && (
                <div className="run-popup-trail" aria-label="Handoff trail">
                  {trail.map((key, i) => (
                    <React.Fragment key={`${key}-${i}`}>
                      {i > 0 && <i>▶</i>}
                      <span>{name(key)}</span>
                    </React.Fragment>
                  ))}
                </div>
              )}

              {running && (
                <div className="run-popup-stage">
                  <span className="run-popup-pulse" />
                  <span>{currentTool ? `${currentTool.label}…` : (run.stage?.label || 'Starting')}</span>
                </div>
              )}

              {!compact && <ToolActivity run={run} limit={4} compact />}

              {!running && (
                <p className="run-popup-result">
                  {run.tools.length === 0
                    ? 'Answered without using any tools.'
                    : `${run.tools.length} tool${run.tools.length === 1 ? '' : 's'} used${failed ? ` · ${failed} did not complete` : ''}`}
                </p>
              )}
            </div>
          )}
        </motion.aside>
      )}
    </AnimatePresence>
  );
}
