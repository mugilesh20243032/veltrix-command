import React from 'react';
import { Breadcrumbs } from './Breadcrumbs';

export function TopBar({
  activeTab,
  telemetry,
  connectedAgent,
  onOpenAgents,
  onOpenSttTrace,
  onToggleLiveStream,
  isLiveStreamOpen,
  eventCount = 0,
  onOpenCmdPalette
}) {
  const hasGpu = telemetry?.gpu && typeof telemetry.gpu === 'object';

  return (
    <header className="top-system-bar">
      <Breadcrumbs activeTab={activeTab} />

      {/* Telemetry Micro-Ticker (Runtime-driven, strictly non-hardcoded) */}
      <div className="telemetry-micro-ticker">
        <div className="ticker-item">
          <span className="ticker-label">CPU:</span>
          <span className="ticker-val">
            {telemetry?.cpu_percent !== null && telemetry?.cpu_percent !== undefined 
              ? `${telemetry.cpu_percent}%` 
              : '—'}
          </span>
        </div>
        <div className="ticker-divider"></div>
        <div className="ticker-item" title="Host System RAM (Physical Memory)">
          <span className="ticker-label" style={{ color: 'var(--sysram-color)' }}>SYS RAM:</span>
          <span className="ticker-val">
            {telemetry?.ram_percent !== null && telemetry?.ram_percent !== undefined 
              ? `${telemetry.ram_percent}%` 
              : '—'}
          </span>
        </div>
        <div className="ticker-divider"></div>
        <div className="ticker-item" title="Dedicated Video RAM (CUDA / GPU Memory)">
          <span className="ticker-label" style={{ color: 'var(--vram-color)' }}>GPU VRAM:</span>
          <span className="ticker-val">
            {hasGpu 
              ? `${telemetry.gpu.memory_percent}%` 
              : (telemetry?.cpu_percent !== null ? 'CPU' : '—')}
          </span>
        </div>
        <div className="ticker-divider"></div>
        <div className="ticker-item" title="GPU Core Temperature">
          <span className="ticker-label">GPU TEMP:</span>
          <span className="ticker-val" style={{ color: 'var(--temp-color)' }}>
            {hasGpu && telemetry.gpu.temperature_c !== null && telemetry.gpu.temperature_c !== undefined 
              ? `${telemetry.gpu.temperature_c}°C` 
              : '—'}
          </span>
        </div>
      </div>

      {/* Topbar Actions */}
      <div className="topbar-actions">
        <div 
          className="active-agent-badge"
          onClick={onOpenAgents}
          title="Click to view all registered agents"
        >
          <div className="active-agent-dot"></div>
          <span>Connected: {(connectedAgent || 'maya').toUpperCase()}</span>
        </div>

        <button 
          className="topbar-btn"
          onClick={onOpenSttTrace}
          title="Inspect Faster-Whisper Local STT Trace"
        >
          <span>🔬 STT Trace</span>
        </button>

        <button 
          className={`topbar-btn ${isLiveStreamOpen ? 'active' : ''}`}
          onClick={onToggleLiveStream}
          title="Toggle Live Event Stream"
        >
          <span>⚡ Live Stream</span>
          {eventCount > 0 && <span className="nav-badge">{eventCount}</span>}
        </button>

        <div className="cmd-k-trigger" onClick={onOpenCmdPalette}>
          <span>Search</span>
          <kbd>Ctrl+K</kbd>
        </div>
      </div>
    </header>
  );
}
