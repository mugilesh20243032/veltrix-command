import React from 'react';
import { AnimatePresence } from 'framer-motion';
import { ToolCard } from './ToolCard';

/** The tool calls of one run, as animated cards. Renders nothing when the run used no tools. */
export function ToolActivity({ run, limit, compact = false }) {
  if (!run || run.tools.length === 0) return null;
  const tools = limit ? run.tools.slice(-limit) : run.tools;
  return (
    <ul className="tool-activity" aria-label="Tool activity">
      <AnimatePresence initial={false}>
        {tools.map((tool) => <ToolCard key={tool.callId} tool={tool} compact={compact} />)}
      </AnimatePresence>
    </ul>
  );
}
