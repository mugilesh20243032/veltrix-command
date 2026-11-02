import React from 'react';

export function AudioVisualizer({ isActive = false }) {
  const bars = Array.from({ length: 24 });

  return (
    <div className={`waveform-visualizer ${isActive ? 'active' : ''}`}>
      {bars.map((_, i) => (
        <div 
          key={i} 
          className="waveform-bar"
          style={{
            animationDelay: `${(i % 6) * 0.12}s`,
            height: isActive ? `${Math.sin(i) * 14 + 16}px` : '3px'
          }}
        />
      ))}
    </div>
  );
}
