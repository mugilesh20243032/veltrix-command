import React from 'react';

export function MayaOrb({ voiceState = 'idle', agentInitial = 'M', connectedAgent = 'maya' }) {
  const isIdle = voiceState === 'idle';
  const isListening = voiceState === 'listening';
  const isReasoning = voiceState === 'reasoning';
  const isExecuting = voiceState === 'executing';
  const isSpeaking = voiceState === 'speaking';
  const isError = voiceState === 'error';

  return (
    <div className={`neural-ai-core-container state-${voiceState}`}>
      {/* 1. Ambient Background Neural Glow */}
      <div className="core-ambient-glow" />

      {/* 2. Speaking Radial Audio Ripples (Radiating Outward) */}
      {isSpeaking && (
        <>
          <div className="audio-ripple ripple-1" />
          <div className="audio-ripple ripple-2" />
        </>
      )}

      {/* 3. Outer Energy Ring with Rotating Geometry */}
      <div className="neural-outer-ring">
        <svg viewBox="0 0 160 160" className="outer-ring-svg">
          <circle
            cx="80"
            cy="80"
            r="72"
            fill="none"
            stroke="var(--brand-primary)"
            strokeWidth="1.5"
            strokeDasharray="6 8"
            className="outer-ring-track"
          />
          {/* Orbital Satellite Nodes */}
          <circle cx="80" cy="8" r="3" fill="var(--brand-primary)" className="orbit-satellite" />
          <circle cx="152" cy="80" r="2.5" fill="var(--brand-hover)" className="orbit-satellite" />
        </svg>
      </div>

      {/* 4. Secondary Counter-Rotating Harmonic Ring */}
      <div className="neural-mid-ring">
        <svg viewBox="0 0 140 140" className="mid-ring-svg">
          <circle
            cx="70"
            cy="70"
            r="60"
            fill="none"
            stroke={isReasoning ? 'var(--brand-secondary)' : 'var(--brand-primary)'}
            strokeWidth="1.2"
            strokeDasharray="4 14"
            className="mid-ring-track"
          />
          <circle cx="70" cy="10" r="2" fill="var(--brand-secondary)" />
        </svg>
      </div>

      {/* 5. Autonomous Particle Field Orbiting Core */}
      <div className="neural-particle-field">
        <span className="particle particle-1" />
        <span className="particle particle-2" />
        <span className="particle particle-3" />
        <span className="particle particle-4" />
      </div>

      {/* 6. Reactive Inner Core Sphere */}
      <div 
        className="neural-core-sphere"
        title={`Active Autonomous Companion: ${connectedAgent.toUpperCase()} (${voiceState.toUpperCase()})`}
      >
        <div className="sphere-inner-glass">
          {/* Center glowing initial */}
          <span className="core-agent-initial">{agentInitial}</span>
        </div>
      </div>
    </div>
  );
}
