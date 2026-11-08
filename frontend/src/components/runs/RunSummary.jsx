import { NOT_COMPLETED } from '../../utils/runReducer';
import React, { useState } from 'react';
import { useRunEvents } from '../../hooks/useRunEvents';
import { ToolActivity } from './ToolActivity';
import { formatDuration } from './ToolCard';

/** Under a finished reply: what the agent did to produce it. Collapsed by default; hidden if no tools were used. */
export function RunSummary({ runId }) {
  const { runs } = useRunEvents();
  const [open, setOpen] = useState(false);
  const run = runs[runId];
  if (!run || run.tools.length === 0) return null;

  const failed = run.tools.filter((t) => NOT_COMPLETED.includes(t.status)).length;
  const label = `${run.tools.length} tool${run.tools.length === 1 ? '' : 's'}`;
  return (
    <div className="run-summary">
      <button type="button" className="run-summary-toggle" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <span>{open ? '▾' : '▸'} USED {label.toUpperCase()}</span>
        {failed > 0 && <em className="run-summary-warn">{failed} DID NOT COMPLETE</em>}
        {run.durationMs != null && <em>{formatDuration(run.durationMs)}</em>}
      </button>
      {open && <ToolActivity run={run} />}
    </div>
  );
}
