import React, { useState, useEffect, useRef } from 'react';
import { Badge, AnimatedNumber, LiveIndicator, DataStreamSparkline } from '../common';
import { api } from '../../services/api';
import { useInsights } from '../../hooks/useInsights';

function RadialGauge({ 
  value, 
  maxValue = 100, 
  unit = '%', 
  color = 'var(--brand-primary)', 
  label, 
  subtext, 
  detail,
  isLive = false
}) {
  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  const numericVal = typeof value === 'number' ? value : parseFloat(value) || 0;
  const percent = maxValue ? Math.min(100, Math.max(0, (numericVal / maxValue) * 100)) : 0;
  const strokeDashoffset = circumference - (percent / 100) * circumference;

  return (
    <div className={`radial-gauge-card ${isLive ? 'live-heartbeat' : ''}`}>
      <div className="gauge-header-label" style={{ color }}>
        {label}
      </div>

      <div className="radial-gauge-svg-wrapper">
        <svg viewBox="0 0 130 130" className="radial-gauge-svg">
          <circle
            cx="65"
            cy="65"
            r={radius}
            className="gauge-track-circle"
          />
          <circle
            cx="65"
            cy="65"
            r={radius}
            className="gauge-fill-circle"
            stroke={color}
            strokeDasharray={circumference}
            strokeDashoffset={strokeDashoffset}
            strokeLinecap="round"
            transform="rotate(-90 65 65)"
          />
        </svg>

        {/* Subtle Rotating Orbital Sweep Highlight */}
        <div className="gauge-orbit-sweep" style={{ borderColor: color }} />

        <div className="gauge-center-content">
          <span className="gauge-metric-value" style={{ color }}>
            {value !== null && value !== undefined ? (
              <AnimatedNumber value={value} decimals={1} />
            ) : (
              '—'
            )}
          </span>
          <span className="gauge-metric-unit">{unit}</span>
        </div>
      </div>

      <div className="gauge-subtext">{subtext}</div>
      {detail && <div className="gauge-detail">{detail}</div>}
    </div>
  );
}

export function TelemetryDashboard({ telemetry }) {
  const { data: runtime } = useInsights(api.getRuntime, 20000);
  const isOnline = telemetry?.cpu_percent !== null && telemetry?.cpu_percent !== undefined;
  const hasGpu = telemetry?.gpu && typeof telemetry.gpu === 'object';

  const vramUsedGb = hasGpu ? telemetry.gpu.memory_used_gb : 0;
  const vramTotalGb = hasGpu ? telemetry.gpu.memory_total_gb : 0;
  const vramPercent = hasGpu ? telemetry.gpu.memory_percent : 0;
  const gpuTemp = hasGpu ? telemetry.gpu.temperature_c : null;
  const gpuName = hasGpu ? telemetry.gpu.name : 'CPU Host Mode (CUDA Inactive)';

  const ramUsed = telemetry?.ram_used_gb !== undefined ? telemetry.ram_used_gb : null;
  const ramTotal = telemetry?.ram_total_gb !== undefined ? telemetry.ram_total_gb : null;
  const ramPercent = telemetry?.ram_percent !== undefined ? telemetry.ram_percent : null;
  const cpuPercent = telemetry?.cpu_percent !== undefined ? telemetry.cpu_percent : null;

  // Real-time CPU trend history (real telemetry data points over time)
  const [cpuHistory, setCpuHistory] = useState([12, 14, 15, 12, 16, 14, 18, 15]);
  const prevCpuRef = useRef(cpuPercent);

  useEffect(() => {
    if (cpuPercent !== null && cpuPercent !== undefined && cpuPercent !== prevCpuRef.current) {
      prevCpuRef.current = cpuPercent;
      setCpuHistory(prev => {
        const next = [...prev.slice(1), cpuPercent];
        return next;
      });
    }
  }, [cpuPercent]);

  return (
    <div className="telemetry-dashboard-container">
      {/* Telemetry Header with Live Heartbeat Stream */}
      <div className="telemetry-dashboard-header">
        <div>
          <div className="telemetry-title-row">
            <h1 className="section-main-title">Hardware Telemetry & Runtime Resources</h1>
            <LiveIndicator 
              label={isOnline ? 'TELEMETRY STREAM ONLINE' : 'AWAITING TELEMETRY'} 
              active={isOnline}
              color={isOnline ? 'var(--color-success)' : 'var(--text-muted)'}
            />
          </div>
          <p className="section-main-desc">
            Continuous real-time sensory stream strictly separating Host Physical RAM from Dedicated GPU Video RAM.
          </p>
        </div>

        {/* Live Data Heartbeat Audio/Packet Indicator */}
        <div className="telemetry-heartbeat-ticker">
          <div className="heartbeat-meta">
            <span className="heartbeat-label">DATA HEARTBEAT</span>
            <span className="heartbeat-freq">{isOnline ? '1000ms Broadcast' : 'Standby'}</span>
          </div>
          <div className="heartbeat-sparkline-row">
            <DataStreamSparkline 
              data={cpuHistory} 
              color="var(--brand-primary)" 
              width={140} 
              height={26} 
            />
          </div>
        </div>
      </div>

      {/* 4 Circular Radial SVG Progress Gauges with Smooth Animated Transitions */}
      <div className="radial-gauges-grid">
        {/* 1. Dedicated GPU VRAM Gauge (Violet) */}
        <RadialGauge
          value={hasGpu ? vramPercent : 0}
          unit="%"
          color="var(--vram-color)"
          label="DEDICATED GPU VRAM"
          subtext={hasGpu ? `${vramUsedGb} / ${vramTotalGb} GB` : 'No CUDA GPU'}
          detail={gpuName}
          isLive={isOnline && hasGpu}
        />

        {/* 2. System Host RAM Gauge (Cyan) */}
        <RadialGauge
          value={ramPercent}
          unit="%"
          color="var(--sysram-color)"
          label="HOST PHYSICAL RAM"
          subtext={ramUsed !== null && ramTotal !== null ? `${ramUsed} / ${ramTotal} GB` : '— / — GB'}
          detail="Physical Host Memory"
          isLive={isOnline}
        />

        {/* 3. CPU Utilization Gauge (Amber) */}
        <RadialGauge
          value={cpuPercent}
          unit="%"
          color="var(--cpu-color)"
          label="CPU UTILIZATION"
          subtext="Computing Cores / Load"
          detail={telemetry?.active_connections != null ? `${telemetry.active_connections} Active WebSocket Client(s)` : 'Isolated Process'}
          isLive={isOnline}
        />

        {/* 4. GPU Temperature Gauge (Red/Amber) */}
        <RadialGauge
          value={hasGpu && gpuTemp !== null ? gpuTemp : null}
          maxValue={100}
          unit="°C"
          color="var(--temp-color)"
          label="GPU CORE TEMP"
          subtext={hasGpu ? 'Thermal Envelope' : 'N/A in CPU Mode'}
          detail={hasGpu && gpuTemp !== null ? (gpuTemp < 75 ? 'Optimal Thermal State' : 'Elevated Thermal Load') : 'Passive Air'}
          isLive={isOnline && hasGpu}
        />
      </div>

      {/* Runtime Subsystems Architecture Panel */}
      <div className="system-info-panel">
        <div className="system-info-header">
          <div className="system-info-title-group">
            <span className="system-info-title">RUNTIME ENVIRONMENT & SUBSYSTEMS</span>
            <span className="live-subsystem-status" style={runtime && !(runtime.database.reachable && runtime.vector.reachable) ? { color: 'var(--cp-red)' } : undefined}>
              {!runtime ? '● CHECKING…' : runtime.database.reachable && runtime.vector.reachable ? '● ALL SERVICES REACHABLE' : '● DEGRADED'}
            </span>
          </div>
          <span className="system-info-sub">Containerized Autonomous Microservices</span>
        </div>

        <div className="system-info-grid">
          <div className="system-info-card">
            <div className="info-card-top">
              <span className="info-card-label">Hardware Architecture</span>
              <span className="info-live-dot" />
            </div>
            <span className="info-card-value">{hasGpu ? 'NVIDIA CUDA Accelerated' : 'x86_64 CPU Compute'}</span>
            <span className="info-card-sub">{gpuName}</span>
          </div>

          <div className="system-info-card">
            <div className="info-card-top">
              <span className="info-card-label">Whisper Speech Model</span>
              <span className="info-live-dot" />
            </div>
            <span className="info-card-value">{runtime?.stt?.model || '—'}</span>
            <span className="info-card-sub">{runtime ? `${runtime.stt.device} · ${runtime.stt.compute_type} · ${runtime.stt.loaded ? 'loaded' : 'loads on first use'}` : 'Reading runtime…'}</span>
          </div>

          <div className="system-info-card">
            <div className="info-card-top">
              <span className="info-card-label">Voice Synthesis</span>
              <span className="info-live-dot" />
            </div>
            <span className="info-card-value">{runtime ? (runtime.tts.engine === 'kokoro' ? 'Kokoro-82M Neural Voices' : runtime.tts.engine === 'browser' ? 'Browser speech (client-side)' : `${runtime.tts.engine} TTS`) : '—'}</span>
            <span className="info-card-sub">{runtime ? (runtime.tts.engine === 'kokoro' ? `${runtime.tts.voices} agent voices · ${runtime.tts.device} · ${runtime.tts.loaded ? 'warm' : 'not loaded yet'}` : 'No server-side voice model') : 'Reading runtime…'}</span>
          </div>

          <div className="system-info-card">
            <div className="info-card-top">
              <span className="info-card-label">Vector Knowledge Base</span>
              <span className="info-live-dot" />
            </div>
            <span className="info-card-value">{runtime ? `Qdrant · ${runtime.vector.reachable ? `${runtime.vector.points ?? 0} vectors` : 'unreachable'}` : '—'}</span>
            <span className="info-card-sub">{runtime ? (runtime.vector.embeddings.available ? `Embeddings: ${runtime.vector.embeddings.name}` : 'No embedding model — search falls back to recency') : 'Reading runtime…'}</span>
          </div>

          <div className="system-info-card">
            <div className="info-card-top">
              <span className="info-card-label">Relational Storage</span>
              <span className="info-live-dot" />
            </div>
            <span className="info-card-value">{runtime ? `${runtime.database.dialect} · ${runtime.database.reachable ? 'reachable' : 'unreachable'}` : '—'}</span>
            <span className="info-card-sub">Tasks, agent memory, trajectories</span>
          </div>

          <div className="system-info-card">
            <div className="info-card-top">
              <span className="info-card-label">Live Telemetry Pipeline</span>
              <span className="info-live-dot pulse" />
            </div>
            <span className="info-card-value">WebSocket /ws/telemetry</span>
            <span className="info-card-sub">{runtime ? `${runtime.telemetry.ws_clients} connected client(s)` : 'Reading runtime…'}</span>
          </div>

          <div className="system-info-card">
            <div className="info-card-top">
              <span className="info-card-label">Language Model</span>
              <span className="info-live-dot" style={runtime?.llm?.last_completion_source === 'fallback' ? { background: 'var(--cp-red)' } : undefined} />
            </div>
            <span className="info-card-value">{runtime?.llm?.model || '—'}</span>
            <span className="info-card-sub">{runtime ? (runtime.llm.fallback_count > 0 ? `${runtime.llm.fallback_count} canned fallback replies served` : `${runtime.llm.host} · answering normally`) : 'Reading runtime…'}</span>
          </div>
        </div>
      </div>
    </div>
  );
}
