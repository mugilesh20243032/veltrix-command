import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { useFx } from '../../fx/FxContext';
import { DecodeText } from './DecodeText';
import { agentKey } from '../../utils/agentKey';
import { AgentAvatar } from './AgentAvatar';

/**
 * Full-width "link established" banner shown whenever the connected agent changes
 * (Maya → specialist, or back). Skipped on first mount and entirely when effects are off.
 * `agents` is used only to look up the new agent's role / department for the caption.
 */
export function HandoffOverlay({ connectedAgent = 'maya', agents = [] }) {
  const { level } = useFx();
  const previous = useRef(connectedAgent);
  const [shown, setShown] = useState(null);

  useEffect(() => {
    if (previous.current === connectedAgent) return undefined;
    const from = previous.current;
    previous.current = connectedAgent;
    if (level === 'off') return undefined;
    const agent = agents.find((a) => agentKey(a) === connectedAgent) || {};
    setShown({
      key: `${from}->${connectedAgent}-${Date.now()}`,
      from: (from || 'maya').toUpperCase(),
      name: (agent.name || connectedAgent || 'maya').toUpperCase(),
      role: agent.role || '',
      dept: agent.department || '',
      agent: agent.name ? agent : (connectedAgent || 'maya'),
    });
    const t = setTimeout(() => setShown(null), level === 'full' ? 2300 : 1400);
    return () => clearTimeout(t);
  }, [connectedAgent, agents, level]);

  return (
    <AnimatePresence>
      {shown && (
        <motion.div
          key={shown.key}
          className="handoff-overlay"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0, transition: { duration: 0.35 } }}
          aria-live="assertive"
        >
          <motion.i className="handoff-bar handoff-bar-top" initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.45, ease: [0.76, 0, 0.24, 1] }} />
          <motion.i className="handoff-bar handoff-bar-bottom" initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.45, delay: 0.08, ease: [0.76, 0, 0.24, 1] }} />
          <div className="handoff-core">
            <motion.div className="handoff-portrait" initial={{ opacity: 0, scale: 0.6, rotate: -8 }} animate={{ opacity: 1, scale: 1, rotate: 0 }} transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}>
              <AgentAvatar agent={shown.agent} size={118} active />
            </motion.div>
            <motion.div className="handoff-kicker" initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.15 }}>
              {shown.from} <span className="handoff-arrow">▶▶▶</span> LINK ESTABLISHED
            </motion.div>
            <div className="handoff-name glitch" data-text={shown.name}>
              <DecodeText text={shown.name} duration={650} delay={150} />
            </div>
            <motion.div className="handoff-meta" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.5 }}>
              {[shown.dept, shown.role].filter(Boolean).join('  //  ')}
            </motion.div>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
