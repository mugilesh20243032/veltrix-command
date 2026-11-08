import React, { useCallback, useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { api } from '../../services/api';
import { useFx } from '../../fx/FxContext';
import { DecodeText } from './DecodeText';
import { GlitchText } from './GlitchText';

const CELLS = 30;
const MIN_STEP_MS = 420;       // pacing: each line stays visible at least this long
const GIVE_UP_MS = 12000;      // never trap the user behind the boot screen

/**
 * "Jack-in" boot screen. It is the app's real loading state: it polls the API health endpoint,
 * waits for the agent registry and the telemetry socket, and tells the user when the backend is
 * cold-starting. When everything has resolved (or GIVE_UP_MS passes) it plays a shutter exit.
 */
export function BootSequence({ agentCount = 0, socketConnected = false, onComplete }) {
  const { level } = useFx();
  const fast = level === 'off';

  const [steps, setSteps] = useState([
    { key: 'core', label: 'RENDER CORE', state: 'running', note: '' },
    { key: 'gateway', label: 'NEURAL LINK // API GATEWAY', state: 'pending', note: '' },
    { key: 'registry', label: 'AGENT REGISTRY', state: 'pending', note: '' },
    { key: 'telemetry', label: 'TELEMETRY STREAM', state: 'pending', note: '' },
    { key: 'maya', label: 'MAYA // COMPANION', state: 'pending', note: '' },
  ]);
  const [phase, setPhase] = useState('boot');   // boot → linked → exit
  const [cold, setCold] = useState(false);
  const startedAt = useRef(Date.now());
  const stepStartedAt = useRef(Date.now());
  const doneRef = useRef(false);
  const onCompleteRef = useRef(onComplete);
  useEffect(() => { onCompleteRef.current = onComplete; });

  const resolveStep = useCallback((key, state, note = '') => {
    setSteps((prev) => {
      const idx = prev.findIndex((s) => s.key === key);
      if (idx < 0 || prev[idx].state === 'ok' || prev[idx].state === 'warn') return prev;
      const next = prev.map((s) => (s.key === key ? { ...s, state, note } : s));
      if (next[idx + 1] && next[idx + 1].state === 'pending') next[idx + 1] = { ...next[idx + 1], state: 'running' };
      stepStartedAt.current = Date.now();
      return next;
    });
  }, []);

  const stateOf = (key) => steps.find((s) => s.key === key)?.state;

  // 1. render core: trivial, but paced so the line is readable
  useEffect(() => {
    const t = setTimeout(() => resolveStep('core', 'ok', 'READY'), fast ? 0 : MIN_STEP_MS);
    return () => clearTimeout(t);
  }, [resolveStep, fast]);

  // 2. gateway: real health poll
  useEffect(() => {
    if (stateOf('gateway') !== 'running') return undefined;
    let cancelled = false;
    const began = Date.now();
    const poll = async () => {
      try {
        const res = await api.getHealth();
        if (cancelled) return;
        const wait = Math.max(0, MIN_STEP_MS - (Date.now() - stepStartedAt.current));
        setTimeout(() => !cancelled && resolveStep('gateway', 'ok', `v${res?.version || '?'} ONLINE`), wait);
      } catch (_) {
        if (cancelled) return;
        if (Date.now() - began > 2500) setCold(true);
        if (Date.now() - began > GIVE_UP_MS) { resolveStep('gateway', 'warn', 'UNREACHABLE'); return; }
        setTimeout(poll, 700);
      }
    };
    poll();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stateOf('gateway')]);

  // 3. registry
  useEffect(() => {
    if (stateOf('registry') !== 'running') return undefined;
    if (agentCount > 0) {
      const wait = Math.max(0, MIN_STEP_MS - (Date.now() - stepStartedAt.current));
      const t = setTimeout(() => resolveStep('registry', 'ok', `${agentCount} AGENTS SYNCED`), wait);
      return () => clearTimeout(t);
    }
    const giveUp = setTimeout(() => resolveStep('registry', 'warn', 'NO AGENTS'), 6000);
    return () => clearTimeout(giveUp);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stateOf('registry'), agentCount]);

  // 4. telemetry socket
  useEffect(() => {
    if (stateOf('telemetry') !== 'running') return undefined;
    if (socketConnected) {
      const wait = Math.max(0, MIN_STEP_MS - (Date.now() - stepStartedAt.current));
      const t = setTimeout(() => resolveStep('telemetry', 'ok', 'LIVE'), wait);
      return () => clearTimeout(t);
    }
    const giveUp = setTimeout(() => resolveStep('telemetry', 'warn', 'OFFLINE'), 4500);
    return () => clearTimeout(giveUp);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stateOf('telemetry'), socketConnected]);

  // 5. maya
  useEffect(() => {
    if (stateOf('maya') !== 'running') return undefined;
    const t = setTimeout(() => resolveStep('maya', 'ok', 'ONLINE'), fast ? 0 : MIN_STEP_MS + 120);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stateOf('maya')]);

  const resolved = steps.filter((s) => s.state === 'ok' || s.state === 'warn').length;
  const progress = resolved / steps.length;
  const allDone = resolved === steps.length;

  // `finish` must keep a stable identity: the parent re-renders every telemetry tick, and a changing
  // callback would restart the timers below forever.
  const finish = useCallback(() => {
    if (doneRef.current) return;
    doneRef.current = true;
    setPhase('exit');
    setTimeout(() => onCompleteRef.current && onCompleteRef.current(), fast ? 60 : 780);
  }, [fast]);

  // boot -> linked once every step has resolved
  useEffect(() => {
    if (allDone && phase === 'boot') setPhase('linked');
  }, [allDone, phase]);

  // linked -> exit after the "LINK ESTABLISHED" beat
  useEffect(() => {
    if (phase !== 'linked') return undefined;
    const t = setTimeout(finish, fast ? 0 : 1050);
    return () => clearTimeout(t);
  }, [phase, finish, fast]);

  // hard stop + skip on any key / click
  useEffect(() => {
    const giveUp = setTimeout(finish, GIVE_UP_MS + 3000);
    const skip = () => finish();
    window.addEventListener('keydown', skip);
    return () => { clearTimeout(giveUp); window.removeEventListener('keydown', skip); };
  }, [finish]);

  const lit = Math.round(progress * CELLS);

  return (
    <div className={`boot-root boot-${phase}`} onClick={finish} role="status" aria-live="polite" aria-label="Starting VELTRIX COMMAND">
      <div className="boot-grid" />
      <div className="boot-stage">
        <svg className="boot-logo" viewBox="0 0 64 64" fill="none" aria-hidden="true">
          <path className="boot-hex boot-hex-outer" d="M32 3 58 18v28L32 61 6 46V18L32 3Z" />
          <path className="boot-hex boot-hex-inner" d="M32 14 49 24v16L32 50 15 40V24L32 14Z" />
          <circle className="boot-core" cx="32" cy="32" r="5" />
        </svg>

        <h1 className="boot-title"><GlitchText>VELTRIX</GlitchText></h1>
        <div className="boot-sub"><DecodeText text="COMMAND // AI OPERATING SYSTEM" duration={900} delay={300} /></div>

        <ul className="boot-log">
          {steps.map((s) => (
            s.state === 'pending' ? null : (
              <motion.li
                key={s.key}
                className={`boot-line boot-${s.state}`}
                initial={{ opacity: 0, x: -14 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ duration: 0.25 }}
              >
                <span className="boot-prompt">&gt;</span>
                <span className="boot-label">{s.label}</span>
                <span className="boot-dots" />
                <span className="boot-status">
                  {s.state === 'running' ? <i className="boot-spin" /> : s.note || (s.state === 'ok' ? 'OK' : 'WARN')}
                </span>
              </motion.li>
            )
          ))}
        </ul>

        {cold && stateOf('gateway') === 'running' && (
          <div className="boot-cold">BACKEND IS WAKING UP (COLD START) — THIS CAN TAKE A MINUTE</div>
        )}

        <div className="boot-bar" aria-hidden="true">
          {Array.from({ length: CELLS }, (_, i) => <i key={i} className={i < lit ? 'on' : ''} />)}
        </div>
        <div className="boot-foot">
          <span>{String(Math.round(progress * 100)).padStart(3, '0')}%</span>
          <span className="boot-hint">PRESS ANY KEY TO SKIP</span>
        </div>

        {phase !== 'boot' && (
          <motion.div
            className="boot-linked"
            initial={{ opacity: 0, scale: 0.92 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.3 }}
          >
            <GlitchText>LINK ESTABLISHED</GlitchText>
          </motion.div>
        )}
      </div>

      {/* shutter: two halves part to reveal the app */}
      <motion.div className="boot-shutter boot-shutter-top" initial={false} animate={{ y: phase === 'exit' ? '-101%' : 0 }} transition={{ duration: 0.7, ease: [0.76, 0, 0.24, 1] }} />
      <motion.div className="boot-shutter boot-shutter-bottom" initial={false} animate={{ y: phase === 'exit' ? '101%' : 0 }} transition={{ duration: 0.7, ease: [0.76, 0, 0.24, 1] }} />
    </div>
  );
}
