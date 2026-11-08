import React from 'react';

/**
 * Text with a recurring RGB-split glitch (pure CSS, see `.glitch` in cyber.css).
 * `hover` makes it glitch only on hover; otherwise it glitches in short bursts on a loop.
 */
export function GlitchText({ children, as: Tag = 'span', hover = false, className = '' }) {
  const text = typeof children === 'string' ? children : '';
  return (
    <Tag className={`glitch ${hover ? 'glitch-hover' : ''} ${className}`} data-text={text}>
      {children}
    </Tag>
  );
}
