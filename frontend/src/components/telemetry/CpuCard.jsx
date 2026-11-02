import React from 'react';

export function CpuCard({ cpuPercent, activeConnections = 1 }) {
  const hasCpu = cpuPercent !== null && cpuPercent !== undefined;

  return (
    <div className="telemetry-hardware-card cpu-card">
      <div className="card-header-badge-row">
        <span className="hardware-type-label cpu">⚙️ CPU LOAD</span>
        <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
          PROCESSOR
        </span>
      </div>

      <div className="telemetry-metric-large">
        <span style={{ color: 'var(--cpu-color)' }}>
          {hasCpu ? `${cpuPercent}%` : '—'}
        </span>
        <span className="telemetry-metric-sub">Active Utilization</span>
      </div>

      <div className="hardware-progress-bar-bg">
        <div 
          className="hardware-progress-bar-fill cpu" 
          style={{ width: `${cpuPercent || 0}%` }}
        />
      </div>

      <div className="hardware-details-list">
        <div className="hardware-detail-row">
          <span>WebSocket Stream:</span>
          <strong style={{ color: '#fff' }}>/ws/telemetry active</strong>
        </div>
        <div className="hardware-detail-row">
          <span>Active WebSocket Clients:</span>
          <strong style={{ color: '#fff' }}>{activeConnections ?? 1}</strong>
        </div>
      </div>
    </div>
  );
}
