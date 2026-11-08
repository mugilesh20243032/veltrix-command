import React, { useState } from 'react';
import { motion } from 'framer-motion';
import { useFx } from '../../fx/FxContext';

/**
 * Route transition. The old view is cut away with a clip-path wipe; the new one is revealed the
 * same way while a short RGB-split "glitch sweep" crosses the viewport. Wrap in
 * <AnimatePresence mode="wait"> and give it a changing `key`.
 */
const variants = {
  initial: { opacity: 0, clipPath: 'inset(0 100% 0 0)', x: -18, filter: 'blur(5px) saturate(1.6)' },
  enter: {
    opacity: 1, clipPath: 'inset(0 0% 0 0)', x: 0, filter: 'blur(0px) saturate(1)',
    transition: { duration: 0.4, ease: [0.22, 1, 0.36, 1] },
  },
  exit: {
    opacity: 0, clipPath: 'inset(0 0 0 100%)', x: 14, filter: 'blur(3px) saturate(1.4)',
    transition: { duration: 0.13, ease: [0.4, 0, 1, 1] },
  },
};

const plain = { initial: { opacity: 0 }, enter: { opacity: 1, transition: { duration: 0.12 } }, exit: { opacity: 0, transition: { duration: 0.08 } } };

export function CyberPage({ children, className = '' }) {
  const { level } = useFx();
  const v = level === 'off' ? plain : variants;
  // Once the enter animation ends, drop filter/clip-path/transform: any of them would trap fixed-position
  // descendants (dialogs, drawers) inside this element instead of the viewport.
  const [settled, setSettled] = useState(false);
  return (
    <motion.div
      className={`cyber-page page-slide-fade-wrapper ${settled ? 'settled' : ''} ${className}`}
      variants={v}
      initial="initial"
      animate="enter"
      exit="exit"
      onAnimationStart={(def) => { if (def === 'initial' || def === 'enter') setSettled(false); }}
      onAnimationComplete={(def) => { if (def === 'enter') setSettled(true); }}
    >
      {level === 'full' && (
        <div className="glitch-sweep" aria-hidden="true">
          <i /><i /><i />
        </div>
      )}
      {children}
    </motion.div>
  );
}
