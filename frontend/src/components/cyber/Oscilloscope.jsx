import React, { useEffect, useRef } from 'react';
import { useFx } from '../../fx/FxContext';

/**
 * Canvas oscilloscope. `level` (0..1) drives the amplitude, so feed it the real microphone / speech
 * level. At rest it draws a quiet trace with faint noise. With effects off it draws one static frame.
 */
export function Oscilloscope({ level = 0, color = '#00f0ff', height = 64, className = '' }) {
  const canvasRef = useRef(null);
  const levelRef = useRef(level);
  const fx = useFx();
  const fxRef = useRef(fx.level);
  levelRef.current = level;
  fxRef.current = fx.level;

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');
    let raf = 0;
    let amp = 0;
    let running = true;

    const fit = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = canvas.clientWidth || 240;
      canvas.width = w * dpr;
      canvas.height = height * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const frame = (now) => {
      if (!running) return;
      const w = canvas.clientWidth || 240;
      const t = now / 1000;
      const live = fxRef.current !== 'off';
      amp += ((Math.min(1, Math.max(0, levelRef.current)) * 0.9 + 0.06) - amp) * 0.18;
      ctx.clearRect(0, 0, w, height);

      // graticule
      ctx.strokeStyle = 'rgba(0,240,255,0.10)';
      ctx.lineWidth = 1;
      for (let x = 0; x <= w; x += 24) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke(); }
      ctx.beginPath(); ctx.moveTo(0, height / 2); ctx.lineTo(w, height / 2); ctx.stroke();

      // trace
      ctx.beginPath();
      for (let x = 0; x <= w; x += 2) {
        const k = x / w;
        const env = Math.sin(k * Math.PI);
        const y = height / 2 + env * amp * (height / 2 - 4) * (
          Math.sin(k * 22 + t * (live ? 7 : 0)) * 0.6
          + Math.sin(k * 51 - t * (live ? 11 : 0)) * 0.3
          + (live ? (Math.random() - 0.5) * 0.25 : 0)
        );
        if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.6;
      if (fxRef.current === 'full') { ctx.shadowColor = color; ctx.shadowBlur = 10; }
      ctx.stroke();
      ctx.shadowBlur = 0;

      if (live) raf = requestAnimationFrame(frame);
    };

    const onVisibility = () => {
      running = !document.hidden;
      if (running) raf = requestAnimationFrame(frame); else cancelAnimationFrame(raf);
    };

    fit();
    window.addEventListener('resize', fit);
    document.addEventListener('visibilitychange', onVisibility);
    raf = requestAnimationFrame(frame);
    return () => {
      running = false;
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', fit);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [color, height, fx.level]);

  return <canvas ref={canvasRef} className={`oscilloscope ${className}`} style={{ width: '100%', height }} aria-hidden="true" />;
}
