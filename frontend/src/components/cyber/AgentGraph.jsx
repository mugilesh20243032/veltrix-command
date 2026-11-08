import React, { useEffect, useRef, useState } from 'react';
import { useFx } from '../../fx/FxContext';
import { agentKey } from '../../utils/agentKey';

const DEPT_COLORS = ['#fcee09', '#00f0ff', '#ff2d95', '#00ff9c', '#ff8a1f', '#4d7cff', '#b26bff', '#1fe0c0'];
const TAU = Math.PI * 2;

/** Place Maya in the centre, one hub per department on an inner ring, agents on an outer ring. */
function buildLayout(agents, w, h) {
  const cx = w / 2;
  const cy = h / 2;
  // an ellipse that uses the whole frame: crowded top/bottom clusters get room to breathe
  const rx = Math.max(160, w / 2 - 80);
  const ry = Math.max(130, h / 2 - 46);
  const R = Math.min(rx, ry);
  const specialists = agents.filter((a) => agentKey(a) !== 'maya');
  const depts = [...new Set(specialists.map((a) => a.department || 'General'))].sort();

  const hubs = [];
  const nodes = [];
  const sector = TAU / Math.max(depts.length, 1);
  depts.forEach((dept, di) => {
    const mid = di * sector - Math.PI / 2;
    const color = DEPT_COLORS[di % DEPT_COLORS.length];
    hubs.push({ dept, color, x: cx + Math.cos(mid) * rx * 0.46, y: cy + Math.sin(mid) * ry * 0.46 });
    const members = specialists.filter((a) => (a.department || 'General') === dept);
    members.forEach((agent, mi) => {
      const spread = sector * 0.8;
      const a = members.length === 1 ? mid : mid - spread / 2 + (mi / (members.length - 1)) * spread;
      nodes.push({ agent, dept, color, hub: hubs[di], x: cx + Math.cos(a) * rx * 0.94, y: cy + Math.sin(a) * ry * 0.94, phase: Math.random() * TAU });
    });
  });
  const mayaAgent = agents.find((a) => agentKey(a) === 'maya') || { agent_key: 'maya', id: 'maya', name: 'Maya', role: 'Central AI Companion', department: 'Central Operations' };
  const maya = { agent: mayaAgent, color: '#fcee09', x: cx, y: cy };
  return { cx, cy, R, rx, ry, hubs, nodes, maya };
}

function hexPath(ctx, x, y, r, rot = 0) {
  ctx.beginPath();
  for (let i = 0; i < 6; i += 1) {
    const a = rot + (i * TAU) / 6;
    const px = x + Math.cos(a) * r;
    const py = y + Math.sin(a) * r;
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  }
  ctx.closePath();
}

const lerp = (a, b, t) => a + (b - a) * t;

export function AgentGraph({ agents = [], connectedAgent = 'maya', onConnect, onInspect }) {
  const wrapRef = useRef(null);
  const canvasRef = useRef(null);
  const layoutRef = useRef(null);
  const stateRef = useRef({ packets: [], comets: [], hover: null, lastSpawn: 0, last: 0 });
  const propsRef = useRef({ agents, connectedAgent, onConnect, onInspect });
  const { level } = useFx();
  const levelRef = useRef(level);
  const drawRef = useRef(null);
  const [tip, setTip] = useState(null);

  propsRef.current = { agents, connectedAgent, onConnect, onInspect };
  levelRef.current = level;

  // streak a comet from Maya to whichever agent was just connected
  const prevConnected = useRef(connectedAgent);
  useEffect(() => {
    const layout = layoutRef.current;
    if (!layout || prevConnected.current === connectedAgent) { prevConnected.current = connectedAgent; return; }
    prevConnected.current = connectedAgent;
    const target = layout.nodes.find((n) => agentKey(n.agent) === connectedAgent);
    if (target) stateRef.current.comets.push({ node: target, t: 0 });
  }, [connectedAgent]);

  useEffect(() => {
    const wrap = wrapRef.current;
    const canvas = canvasRef.current;
    if (!wrap || !canvas) return undefined;
    const ctx = canvas.getContext('2d');
    let raf = 0;
    let running = true;
    let size = { w: 0, h: 0 };

    const resize = () => {
      const rect = wrap.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      size = { w: Math.max(320, rect.width), h: Math.max(320, rect.height) };
      canvas.width = size.w * dpr;
      canvas.height = size.h * dpr;
      canvas.style.width = `${size.w}px`;
      canvas.style.height = `${size.h}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      layoutRef.current = buildLayout(propsRef.current.agents, size.w, size.h);
      draw(performance.now());
    };

    const spawnPacket = (layout, big = false) => {
      const nodes = layout.nodes;
      if (!nodes.length) return;
      const node = nodes[Math.floor(Math.random() * nodes.length)];
      const outbound = Math.random() > 0.45;
      stateRef.current.packets.push({ node, t: 0, outbound, speed: 0.35 + Math.random() * 0.45, big });
    };

    const pointOnRoute = (layout, node, t, outbound) => {
      // route: maya -> hub -> node (or the reverse)
      const a = outbound ? layout.maya : node;
      const b = outbound ? node : layout.maya;
      const hub = node.hub;
      const p = outbound ? t : 1 - t;
      if (p < 0.5) return { x: lerp(layout.maya.x, hub.x, p * 2), y: lerp(layout.maya.y, hub.y, p * 2) };
      return { x: lerp(hub.x, node.x, (p - 0.5) * 2), y: lerp(hub.y, node.y, (p - 0.5) * 2), a, b };
    };

    function draw(now) {
      const layout = layoutRef.current;
      if (!layout) return;
      const lvl = levelRef.current;
      const glow = lvl === 'full';
      const st = stateRef.current;
      const { connectedAgent: active } = propsRef.current;
      const time = now / 1000;
      const { w, h } = size;
      ctx.clearRect(0, 0, w, h);

      // concentric dashed rings, slowly counter-rotating
      ctx.save();
      ctx.translate(layout.cx, layout.cy);
      [0.45, 0.92].forEach((k, i) => {
        ctx.lineDashOffset = lvl === 'off' ? 0 : (i ? 1 : -1) * time * 6;
        ctx.beginPath();
        ctx.setLineDash([4, 10]);
        ctx.strokeStyle = 'rgba(0,240,255,0.14)';
        ctx.lineWidth = 1;
        ctx.ellipse(0, 0, layout.rx * k, layout.ry * k, 0, 0, TAU);
        ctx.stroke();
      });
      ctx.restore();
      ctx.setLineDash([]);

      // links: maya -> hub -> node
      layout.hubs.forEach((hub) => {
        ctx.strokeStyle = `${hub.color}55`;
        ctx.lineWidth = 1.2;
        ctx.beginPath(); ctx.moveTo(layout.maya.x, layout.maya.y); ctx.lineTo(hub.x, hub.y); ctx.stroke();
      });
      layout.nodes.forEach((n) => {
        const isActive = agentKey(n.agent) === active;
        ctx.strokeStyle = isActive ? '#fcee09' : `${n.color}30`;
        ctx.lineWidth = isActive ? 2 : 0.8;
        ctx.beginPath(); ctx.moveTo(n.hub.x, n.hub.y); ctx.lineTo(n.x, n.y); ctx.stroke();
      });

      // department hubs
      layout.hubs.forEach((hub) => {
        hexPath(ctx, hub.x, hub.y, 9, time * 0.2);
        ctx.fillStyle = '#0a0a12';
        ctx.fill();
        ctx.strokeStyle = hub.color;
        ctx.lineWidth = 1.4;
        if (glow) { ctx.shadowColor = hub.color; ctx.shadowBlur = 10; }
        ctx.stroke();
        ctx.shadowBlur = 0;
        ctx.fillStyle = hub.color;
        ctx.font = '600 10px "Share Tech Mono", monospace';
        ctx.textAlign = 'center';
        ctx.fillText(hub.dept.toUpperCase(), hub.x, hub.y - 16);
      });

      // packets (ambient data flow)
      st.packets.forEach((p) => {
        const pos = pointOnRoute(layout, p.node, p.t, p.outbound);
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, 2.4, 0, TAU);
        ctx.fillStyle = p.node.color;
        if (glow) { ctx.shadowColor = p.node.color; ctx.shadowBlur = 12; }
        ctx.fill();
        ctx.shadowBlur = 0;
      });

      // handoff comets: a bright streak with a trail
      st.comets.forEach((c) => {
        for (let k = 0; k < 14; k += 1) {
          const t = Math.max(0, c.t - k * 0.018);
          const pos = pointOnRoute(layout, c.node, t, true);
          ctx.beginPath();
          ctx.arc(pos.x, pos.y, Math.max(0.6, 5 - k * 0.32), 0, TAU);
          ctx.fillStyle = `rgba(252,238,9,${Math.max(0, 1 - k * 0.07)})`;
          if (glow && k < 3) { ctx.shadowColor = '#fcee09'; ctx.shadowBlur = 22; }
          ctx.fill();
          ctx.shadowBlur = 0;
        }
      });

      // agent nodes
      layout.nodes.forEach((n) => {
        const isActive = agentKey(n.agent) === active;
        const isHover = st.hover && agentKey(st.hover.agent) === agentKey(n.agent);
        const pulse = lvl === 'off' ? 0 : Math.sin(time * 1.6 + n.phase) * 0.5 + 0.5;
        const r = isActive ? 11 : isHover ? 10 : 6.5 + pulse * 0.8;
        hexPath(ctx, n.x, n.y, r, Math.PI / 6);
        ctx.fillStyle = isActive ? '#fcee09' : isHover ? n.color : '#0b0b14';
        if (glow && (isActive || isHover)) { ctx.shadowColor = isActive ? '#fcee09' : n.color; ctx.shadowBlur = 18; }
        ctx.fill();
        ctx.strokeStyle = isActive ? '#fff75c' : n.color;
        ctx.lineWidth = isActive || isHover ? 2 : 1.2;
        ctx.stroke();
        ctx.shadowBlur = 0;
        if (isActive && lvl !== 'off') {
          ctx.beginPath();
          ctx.arc(n.x, n.y, 17 + Math.sin(time * 3) * 2.5, 0, TAU);
          ctx.strokeStyle = 'rgba(252,238,9,0.5)';
          ctx.lineWidth = 1;
          ctx.stroke();
        }
        if (isActive || isHover || size.w > 980) {
          ctx.fillStyle = isActive ? '#fcee09' : isHover ? '#ffffff' : 'rgba(155,166,207,0.78)';
          ctx.font = `${isActive || isHover ? 700 : 500} 11px Rajdhani, sans-serif`;
          ctx.textAlign = 'center';
          const dy = n.y < layout.cy ? -(r + 8) : r + 15;
          ctx.fillText(n.agent.name || n.agent.id, n.x, n.y + dy);
        }
      });

      // maya core: layered pulsing rings
      const m = layout.maya;
      [34, 26].forEach((rad, i) => {
        ctx.beginPath();
        ctx.arc(m.x, m.y, rad + (lvl === 'off' ? 0 : Math.sin(time * 1.4 + i) * 3), 0, TAU);
        ctx.strokeStyle = i ? 'rgba(252,238,9,0.55)' : 'rgba(0,240,255,0.35)';
        ctx.lineWidth = 1.2;
        ctx.stroke();
      });
      hexPath(ctx, m.x, m.y, 20, time * 0.3);
      ctx.fillStyle = '#14140a';
      if (glow) { ctx.shadowColor = '#fcee09'; ctx.shadowBlur = 26; }
      ctx.fill();
      ctx.strokeStyle = '#fcee09';
      ctx.lineWidth = 2.2;
      ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.fillStyle = '#fcee09';
      ctx.font = '700 15px Orbitron, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText('M', m.x, m.y + 1);
      ctx.textBaseline = 'alphabetic';
    }

    drawRef.current = draw;

    const loop = (now) => {
      if (!running) return;
      const st = stateRef.current;
      const lvl = levelRef.current;
      const dt = Math.min(0.05, (now - (st.last || now)) / 1000);
      st.last = now;
      const layout = layoutRef.current;
      if (layout && lvl !== 'off') {
        const interval = lvl === 'full' ? 380 : 900;
        if (now - st.lastSpawn > interval && st.packets.length < (lvl === 'full' ? 26 : 8)) { spawnPacket(layout); st.lastSpawn = now; }
        st.packets.forEach((p) => { p.t += dt * p.speed; });
        st.packets = st.packets.filter((p) => p.t < 1);
        st.comets.forEach((c) => { c.t += dt * 0.9; });
        st.comets = st.comets.filter((c) => c.t < 1.4);
        draw(now);
      }
      raf = requestAnimationFrame(loop);
    };

    const onVisibility = () => {
      running = !document.hidden;
      if (running) { stateRef.current.last = 0; raf = requestAnimationFrame(loop); } else cancelAnimationFrame(raf);
    };

    const ro = new ResizeObserver(resize);
    ro.observe(wrap);
    document.addEventListener('visibilitychange', onVisibility);
    resize();
    raf = requestAnimationFrame(loop);

    return () => {
      running = false;
      cancelAnimationFrame(raf);
      ro.disconnect();
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [agents.length]);

  // rebuild layout if the agent list identity changes (e.g. department filter)
  useEffect(() => {
    if (size0(wrapRef)) layoutRef.current = buildLayout(agents, wrapRef.current.clientWidth, wrapRef.current.clientHeight);
  }, [agents]);

  const hitTest = (evt) => {
    const layout = layoutRef.current;
    if (!layout) return null;
    const rect = canvasRef.current.getBoundingClientRect();
    const x = evt.clientX - rect.left;
    const y = evt.clientY - rect.top;
    let best = null;
    let bestD = 18;
    layout.nodes.forEach((n) => { const d = Math.hypot(n.x - x, n.y - y); if (d < bestD) { best = n; bestD = d; } });
    if (Math.hypot(layout.maya.x - x, layout.maya.y - y) < 24) best = layout.maya;
    return best ? { node: best, x, y } : null;
  };

  const onMove = (evt) => {
    const hit = hitTest(evt);
    stateRef.current.hover = hit ? hit.node : null;
    setTip(hit ? { x: hit.x, y: hit.y, agent: hit.node.agent } : null);
    canvasRef.current.style.cursor = hit ? 'pointer' : 'default';
    if (levelRef.current === 'off' && drawRef.current) drawRef.current(performance.now());  // static mode: redraw on hover
  };
  const onClick = (evt) => {
    const hit = hitTest(evt);
    if (hit && propsRef.current.onInspect) propsRef.current.onInspect(hit.node.agent);
  };
  const onDouble = (evt) => {
    const hit = hitTest(evt);
    if (hit && propsRef.current.onConnect) propsRef.current.onConnect(agentKey(hit.node.agent));
  };

  return (
    <div className="agent-graph-frame" ref={wrapRef}>
      <span className="cp-bracket cp-bracket-tl" />
      <span className="cp-bracket cp-bracket-br" />
      <canvas
        ref={canvasRef}
        role="img"
        aria-label={`Live network of ${agents.length} agents around Maya`}
        onMouseMove={onMove}
        onMouseLeave={() => { stateRef.current.hover = null; setTip(null); }}
        onClick={onClick}
        onDoubleClick={onDouble}
      />
      <div className="agent-graph-hint">CLICK = INSPECT &nbsp;·&nbsp; DOUBLE-CLICK = CONNECT</div>
      {tip && (
        <div className="agent-graph-tip" style={{ left: Math.min(tip.x + 16, (wrapRef.current?.clientWidth || 600) - 230), top: tip.y + 14 }}>
          <b>{tip.agent.name || tip.agent.id}</b>
          <span>{tip.agent.role || tip.agent.department}</span>
        </div>
      )}
    </div>
  );
}

function size0(ref) { return ref.current && ref.current.clientWidth > 0; }
