import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { useFx } from '../../fx/FxContext';
import { DecodeText } from './DecodeText';
import { agentKey } from '../../utils/agentKey';
import { AgentAvatar } from './AgentAvatar';

/**
 * Full-width "link established" banner shown whenever the connected agent changes
 * (Maya → specialist, or back). Skipped on first mount and entirely when effects are off.
 *
 * It fires from the real `agent.handoff` run event (`handoff`) the moment the pipeline hands over, and from a
 * change of `connectedAgent` for switches that do not go through a run (e.g. picking an agent by hand). The
 * second is suppressed when the first already showed the same handoff.
 * `agents` is used only to look up the new agent's role / department for the caption.
 */
export function HandoffOverlay({ connectedAgent = 'maya', agents = [], handoff = null }) {
  const { level } = useFx();
  const previous = useRef(connectedAgent);
  const lastEvent = useRef(null);
  const hideTimer = useRef(null);
  const [shown, setShown] = useState(null);

  // The hide timer lives outside the effects so a re-render (e.g. the agents list refreshing) cannot cancel it.
  useEffect(() => () => { if (hideTimer.current) clearTimeout(hideTimer.current); }, []);

  const show = useCallback((from, toKey) => {
    if (level === 'off') return;
    const agent = agents.find((a) => agentKey(a) === toKey) || {};
    const fromAgent = agents.find((a) => agentKey(a) === from);
    setShown({
      key: `${from}->${toKey}-${Date.now()}`,
      from: ((fromAgent && fromAgent.name) || from || 'maya').toUpperCase(),
      name: (agent.name || toKey || 'maya').toUpperCase(),
      role: agent.role || '',
      dept: agent.department || '',
      agent: agent.name ? agent : (toKey || 'maya'),
    });
    if (hideTimer.current) clearTimeout(hideTimer.current);
    hideTimer.current = setTimeout(() => setShown(null), level === 'full' ? 2300 : 1400);
  }, [agents, level]);

  useEffect(() => {
    if (!handoff || handoff.key === lastEvent.current) return;
    lastEvent.current = handoff.key;
    previous.current = handoff.to;            // so the connectedAgent change that follows does not show it twice
    show(handoff.from, handoff.to);
  }, [handoff, show]);

  useEffect(() => {
    if (previous.current === connectedAgent) return;
    const from = previous.current;
    previous.current = connectedAgent;
    show(from, connectedAgent);
  }, [connectedAgent, show]);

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
