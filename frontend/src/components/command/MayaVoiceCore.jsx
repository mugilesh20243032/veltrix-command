import React, { useState, useEffect, useRef } from 'react';

const OPERATIONAL_STATES = ['IDLE', 'LISTENING', 'REASONING', 'EXECUTING', 'SPEAKING'];

export function MayaVoiceCore({
  voiceState = 'idle',
  onToggleListening,
  connectedAgent = 'maya',
  agentInitial = 'M',
  isAutoListenActive = false,
  audioLevel = 0
}) {
  const [waveData, setWaveData] = useState(() => Array.from({ length: 32 }, () => 6));
  const animFrameRef = useRef(null);
  const timeRef = useRef(0);

  const isListening = voiceState === 'listening';
  const isSpeechDetected = voiceState === 'speech_detected';
  const isSpeaking = voiceState === 'speaking';
  const isReasoning = voiceState === 'reasoning';
  const isExecuting = voiceState === 'executing';
  const isIdle = voiceState === 'idle';

  // 60FPS Reactive Organic Waveform Generator driven by real microphone energy
  useEffect(() => {
    const updateWaveform = () => {
      timeRef.current += 0.06;
      const t = timeRef.current;

      const newWave = Array.from({ length: 32 }, (_, i) => {
        let amp = 6;
        if (isListening || isSpeechDetected) {
          // React to REAL microphone energy: when silent, amp is quiet baseline (3-4px).
          // When speaking, amp scales proportionally with real audioLevel (up to 30px).
          const dynamicAmp = 4 + (audioLevel || 0) * 24;
          const wave1 = Math.sin(t * 3.5 + i * 0.35) * dynamicAmp;
          const wave2 = Math.cos(t * 5.2 - i * 0.5) * (dynamicAmp * 0.6);
          const peak = Math.exp(-Math.pow((i - 16) / 9, 2)); // Center bell curve
          amp = Math.max(3, 4 + (wave1 + wave2) * peak);
        } else if (isSpeaking) {
          // Rhythmic undulating neural TTS voice pattern
          const wave = Math.sin(t * 2.8 + i * 0.4) * 14 + Math.sin(t * 1.4) * 8;
          amp = Math.max(4, 12 + Math.abs(wave));
        } else if (isReasoning || isExecuting) {
          // Scanning harmonic frequency sweep
          const sweep = Math.sin(t * 4 + i * 0.6) * 10;
          amp = Math.max(4, 9 + sweep);
        } else {
          // Gentle organic breathing wave when idle
          const breath = Math.sin(t * 1.2 + i * 0.25) * 4;
          amp = Math.max(3, 5 + breath);
        }
        return Math.round(amp);
      });

      setWaveData(newWave);
      animFrameRef.current = requestAnimationFrame(updateWaveform);
    };

    animFrameRef.current = requestAnimationFrame(updateWaveform);
    return () => {
      if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current);
    };
  }, [voiceState, isListening, isSpeechDetected, isSpeaking, isReasoning, isExecuting, audioLevel]);

  // Split wave bars for left and right flanks
  const leftBars = waveData.slice(0, 16);
  const rightBars = waveData.slice(16, 32);

  return (
    <div className={`maya-voice-core-panel state-${voiceState}`}>
      {/* Top Header Row: Status Indicator & Technical Philosophy Tags */}
      <div className="voice-core-header-row">
        {/* Top-Left Active Mode Tag */}
        <div className={`voice-core-status-pill ${isListening || isSpeechDetected ? 'listening' : ''} ${isAutoListenActive ? 'auto-active' : ''}`}>
          <span className="status-pill-dot" />
          <span className="status-pill-text">
            {isSpeechDetected
              ? 'SPEECH DETECTED'
              : (isListening 
                  ? (isAutoListenActive ? 'AUTO VAD' : 'LISTENING') 
                  : (isSpeaking 
                      ? (isAutoListenActive ? 'BARGE-IN' : 'SPEAKING') 
                      : (isAutoListenActive ? 'AUTO ON' : voiceState.toUpperCase())))}
          </span>
          {/* Mini 4-Bar Equalizer */}
          <div className="mini-equalizer-bars">
            <span className="mini-bar b1" />
            <span className="mini-bar b2" />
            <span className="mini-bar b3" />
            <span className="mini-bar b4" />
          </div>
        </div>

        {/* Top-Right Technical Process Tags */}
        <div className="neural-process-tags">
          <span className="process-tag active">THINK</span>
          <span className="process-tag">PLAN</span>
          <span className="process-tag">EXECUTE</span>
          <span className="process-tag">EVOLVE</span>
        </div>
      </div>

      {/* Central Golden Neural Orb (Preserving Maya Identity) */}
      <div className="maya-upper-orb-wrapper">
        <div className="ambient-orb-halo" />
        
        {/* Outer Orbiting Energy Ring */}
        <div className="orb-concentric-track track-outer">
          <svg viewBox="0 0 160 160" className="track-svg">
            <circle cx="80" cy="80" r="74" fill="none" stroke="rgba(245, 158, 11, 0.4)" strokeWidth="1.2" strokeDasharray="6 8" />
            <circle cx="80" cy="6" r="3" fill="#F59E0B" className="satellite-dot" />
            <circle cx="154" cy="80" r="2.5" fill="#FBBF24" className="satellite-dot" />
          </svg>
        </div>

        {/* Mid Harmonic Counter-Ring */}
        <div className="orb-concentric-track track-mid">
          <svg viewBox="0 0 140 140" className="track-svg">
            <circle cx="70" cy="70" r="62" fill="none" stroke="rgba(139, 92, 246, 0.35)" strokeWidth="1" strokeDasharray="4 12" />
            <circle cx="70" cy="8" r="2.2" fill="#8B5CF6" />
          </svg>
        </div>

        {/* Core Glowing Sphere with Initial */}
        <div className="orb-sphere-core">
          <span className="orb-initial">{agentInitial}</span>
        </div>
      </div>

      {/* Primary Microphone Voice Interaction Module */}
      <div className="voice-mic-visualizer-container">
        {/* Left Flanking Audio Waveform */}
        <div className="flanking-waveform left-flank">
          {leftBars.map((height, i) => (
            <div
              key={i}
              className="flank-bar"
              style={{
                height: `${height}px`,
                opacity: 0.35 + (i / 16) * 0.65
              }}
            />
          ))}
        </div>

        {/* Center Live Microphone Button with Concentric Animated Pulse Rings */}
        <div 
          className={`interactive-mic-wrapper ${isListening ? 'active-listening' : ''}`}
          onClick={onToggleListening}
          role="button"
          tabIndex={0}
          title={isListening ? 'Click to stop listening' : 'Tap to speak with Maya'}
        >
          {/* Continuous Concentric Breathing Rings */}
          <div className="mic-pulse-ring ring-1" />
          <div className="mic-pulse-ring ring-2" />
          <div className="mic-pulse-ring ring-3" />

          {/* Central Microphone Touchpoint */}
          <div className="mic-button-core">
            <svg 
              width="24" 
              height="24" 
              viewBox="0 0 24 24" 
              fill="none" 
              stroke="currentColor" 
              strokeWidth="2.2" 
              strokeLinecap="round" 
              strokeLinejoin="round"
              className="mic-vector-icon"
            >
              <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
              <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
              <line x1="12" y1="19" x2="12" y2="22" />
            </svg>
          </div>
        </div>

        {/* Right Flanking Audio Waveform */}
        <div className="flanking-waveform right-flank">
          {rightBars.map((height, i) => (
            <div
              key={i}
              className="flank-bar"
              style={{
                height: `${height}px`,
                opacity: 1 - (i / 16) * 0.65
              }}
            />
          ))}
        </div>
      </div>

      {/* Direct Voice Interaction Label */}
      <div className="mic-caption-group" onClick={onToggleListening} style={{ cursor: 'pointer' }}>
        <div className="mic-primary-label">
          {isListening 
            ? 'Listening... (Speak naturally)' 
            : (isSpeaking 
                ? 'Speaking (Speak to interrupt)' 
                : (isAutoListenActive ? 'Continuous Voice Active' : 'Tap to speak'))}
        </div>
        <div className="mic-sub-label">
          {isListening 
            ? 'VAD active • Take your time to think' 
            : (isSpeaking 
                ? 'Barge-in enabled • Interrupt anytime' 
                : (isAutoListenActive ? 'Auto-listening loop engaged' : 'Real-time continuous voice interaction'))}
        </div>
      </div>

      {/* Bottom Operational State Pipeline Selector Row */}
      <div className="voice-core-states-row">
        {OPERATIONAL_STATES.map(st => {
          const isActive = voiceState.toUpperCase() === st || (st === 'LISTENING' && isSpeechDetected);
          return (
            <div 
              key={st} 
              className={`core-state-indicator ${isActive ? 'active' : ''} ${st.toLowerCase()}`}
            >
              <span className="state-indicator-dot" />
              <span className="state-indicator-name">{st === 'LISTENING' && isSpeechDetected ? 'VOICE' : st}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
