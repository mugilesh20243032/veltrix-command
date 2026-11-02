import React from 'react';

export function GpuVramCard({ gpu }) {
  const hasGpu = gpu && typeof gpu === 'object';
  const vramUsedGb = hasGpu ? gpu.memory_used_gb : null;
  const vramTotalGb = hasGpu ? gpu.memory_total_gb : null;
  const vramPercent = hasGpu ? gpu.memory_percent : null;
  const gpuTemp = hasGpu ? gpu.temperature_c : null;
  const gpuName = hasGpu ? gpu.name : null;

  return (
    <div className="telemetry-hardware-card vram-card">
      <div className="card-header-badge-row">
        <span className="hardware-type-label vram">⚡ DEDICATED GPU VRAM</span>
        <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
          CUDA / VIDEO MEMORY
        </span>
      </div>

      <div className="telemetry-metric-large">
        {hasGpu ? (
          <>
            <span style={{ color: 'var(--vram-color)' }}>{vramUsedGb}</span>
            <span className="telemetry-metric-sub">/ {vramTotalGb} GB ({vramPercent}%)</span>
          </>
        ) : (
          <span style={{ fontSize: '1rem', color: 'var(--text-muted)' }}>No Dedicated GPU Detected</span>
        )}
      </div>

      <div className="hardware-progress-bar-bg">
        <div 
          className="hardware-progress-bar-fill vram" 
          style={{ width: `${vramPercent || 0}%` }}
        />
      </div>

      <div className="hardware-details-list">
        <div className="hardware-detail-row">
          <span>Hardware Device:</span>
          <strong style={{ color: '#fff' }}>{gpuName || 'CPU Host Mode (CUDA inactive)'}</strong>
        </div>
        <div className="hardware-detail-row">
          <span>Whisper Compute Device:</span>
          <strong style={{ color: 'var(--brand-primary)' }}>
            {hasGpu ? 'cuda (float16)' : 'cpu (int8)'}
          </strong>
        </div>
        <div className="hardware-detail-row">
          <span>GPU Core Temperature:</span>
          <strong style={{ color: 'var(--temp-color)' }}>
            {gpuTemp !== null && gpuTemp !== undefined ? `${gpuTemp}°C` : 'N/A'}
          </strong>
        </div>
      </div>
    </div>
  );
}
