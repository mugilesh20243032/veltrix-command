import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';

/**
 * Visual-effects level for the whole app.
 *   full — scanlines, beam, grain, glitches, canvas glow, page-transition glitch bars
 *   lite — static scanlines, calmer motion, fewer particles, no grain / glitching
 *   off  — no decorative motion at all (also the default when the OS asks for reduced motion)
 * The level is stored on <html data-fx="…"> so plain CSS can react to it.
 */
const STORAGE_KEY = 'veltrix.fx';
const LEVELS = ['full', 'lite', 'off'];

const FxContext = createContext({ level: 'full', setLevel: () => {}, cycle: () => {}, enabled: true });

function readInitialLevel() {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (LEVELS.includes(saved)) return saved;
  } catch (_) { /* storage blocked: fall through */ }
  const prefersReduced = typeof window !== 'undefined'
    && window.matchMedia
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  return prefersReduced ? 'off' : 'full';
}

export function FxProvider({ children }) {
  const [level, setLevelState] = useState(readInitialLevel);

  useEffect(() => {
    document.documentElement.dataset.fx = level;
  }, [level]);

  const setLevel = useCallback((next) => {
    if (!LEVELS.includes(next)) return;
    setLevelState(next);
    try { window.localStorage.setItem(STORAGE_KEY, next); } catch (_) { /* ignore */ }
  }, []);

  const cycle = useCallback(() => {
    setLevelState((current) => {
      const next = LEVELS[(LEVELS.indexOf(current) + 1) % LEVELS.length];
      try { window.localStorage.setItem(STORAGE_KEY, next); } catch (_) { /* ignore */ }
      return next;
    });
  }, []);

  const value = useMemo(() => ({ level, setLevel, cycle, enabled: level !== 'off' }), [level, setLevel, cycle]);
  return <FxContext.Provider value={value}>{children}</FxContext.Provider>;
}

export const useFx = () => useContext(FxContext);
