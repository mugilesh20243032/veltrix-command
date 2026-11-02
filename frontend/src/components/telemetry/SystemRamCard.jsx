import React from 'react';

export function SystemRamCard({ ramUsedGb, ramTotalGb, ramPercent }) {
  const hasRam = ramUsedGb !== null && ramUsedGb !== undefined;

  return (
    <div className="telemetry-hardware-card sysram-card">
      <div className="card-header-badge-row">
        <span className="hardware-type-label sysram">🖥️ HOST SYSTEM RAM</span>
        <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
          CPU / SYSTEM MEMORY
        </span>
      </div>

      <div className="telemetry-metric-large">
        {hasRam ? (
          <>
            <span style={{ color: 'var(--sysram-color)' }}>{ramUsedGb}</span>
            <span className="telemetry-metric-sub">/ {ramTotalGb} GB ({ramPercent}%)</span>
          </>
        ) : (
          <span style={{ fontSize: '1rem', color: 'var(--text-muted)' }}>Awaiting telemetry...</span>
        )}
      </div>

      <div className="hardware-progress-bar-bg">
        <div 
          className="hardware-progress-bar-fill sysram" 
          style={{ width: `${ramPercent || 0}%` }}
        />
      </div>

      <div className="hardware-details-list">
        <div className="hardware-detail-row">
          <span>Memory Architecture:</span>
          <strong style={{ color: '#fff' }}>Host Physical RAM</strong>
        </div>
        <div className="hardware-detail-row">
          <span>Virtual Memory Management:</span>
          <strong style={{ color: '#fff' }}>Operating System Paging & Swap</strong>
        </div>
        <div className="hardware-detail-row">
          <span>Host RAM Utilization:</span>
          <strong style={{ color: 'var(--color-success)' }}>
            {hasRam ? `${ramPercent}%` : '—'}
          </strong>
        </div>
      </div>
    </div>
  );
}
