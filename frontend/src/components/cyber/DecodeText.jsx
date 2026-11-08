import React, { useEffect, useRef, useState } from 'react';
import { useFx } from '../../fx/FxContext';

const GLYPHS = '!<>-_\\/[]{}—=+*^?#01ΔΣΞ';

/**
 * Text that scrambles through random glyphs and resolves left-to-right into its final value.
 * Re-runs whenever `text` (or `replayKey`) changes. With effects off it renders the text immediately.
 */
export function DecodeText({ text = '', duration = 700, delay = 0, replayKey, as: Tag = 'span', className = '' }) {
  const { level } = useFx();
  const [shown, setShown] = useState(level === 'off' ? text : '');
  const frame = useRef(0);

  useEffect(() => {
    if (level === 'off' || !text) {
      setShown(text);
      return undefined;
    }
    let start = 0;
    let timer = 0;
    const tick = (now) => {
      if (!start) start = now;
      const progress = Math.min(1, (now - start) / duration);
      const resolved = Math.floor(progress * text.length);
      let out = text.slice(0, resolved);
      for (let i = resolved; i < text.length; i += 1) {
        out += text[i] === ' ' ? ' ' : GLYPHS[Math.floor(Math.random() * GLYPHS.length)];
      }
      setShown(out);
      if (progress < 1) frame.current = requestAnimationFrame(tick);
    };
    timer = window.setTimeout(() => { frame.current = requestAnimationFrame(tick); }, delay);
    return () => { window.clearTimeout(timer); cancelAnimationFrame(frame.current); };
  }, [text, duration, delay, replayKey, level]);

  return <Tag className={className} aria-label={text}>{shown || ' '}</Tag>;
}
