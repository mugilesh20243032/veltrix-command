import React, { useState } from 'react';

const DEFAULT_STREAM_LOGS = [
  { time: '19:42:31', tag: 'SYS.INIT', desc: 'Maya interface ready' },
  { time: '19:42:32', tag: 'WS.STREAM', desc: 'Telemetry stream online (100ms)' },
  { time: '19:42:33', tag: 'VAD.AUDIO', desc: 'Microphone initialized' },
  { time: '19:42:35', tag: 'ORCHESTRATOR', desc: 'Maya ready for instructions' },
  { time: '19:42:36', tag: 'AGENT.NET', desc: '38 specialists online' },
  { time: '19:42:38', tag: 'STT.MODEL', desc: 'Faster-Whisper loaded (tiny)' }
];

export function CommandLiveStream({ events = [], onOpenFullDrawer }) {
  const [isCollapsed, setIsCollapsed] = useState(false);

  // Combine live dynamic events with default telemetry stream
  const displayEvents = events.length > 0
    ? events.slice(0, 6).map((e, idx) => ({
        time: e.time || e.timestamp ? new Date(e.timestamp || Date.now()).toLocaleTimeString() : '19:42:38',
        tag: (e.type || e.event_type || 'SYS.EVENT').toUpperCase().slice(0, 12),
        desc: typeof e.data === 'object' ? JSON.stringify(e.data).slice(0, 45) : (e.data || e.message || 'Subsystem event')
      }))
    : DEFAULT_STREAM_LOGS;

  return (
    <div className="command-live-stream-panel">
      {/* Header matching reference image */}
      <div 
        className="stream-panel-header"
        onClick={() => setIsCollapsed(!isCollapsed)}
        style={{ cursor: 'pointer' }}
      >
        <div className="stream-header-left">
          <span className="stream-lightning-icon">⚡</span>
          <span className="stream-header-title">Live Activity Stream</span>
          <span className="stream-live-pill">
            <span className="stream-live-dot" />
            LIVE
          </span>
        </div>

        <button 
          type="button"
          className="stream-collapse-toggle"
          title={isCollapsed ? 'Expand stream' : 'Collapse stream'}
        >
          <svg 
            width="14" 
            height="14" 
            viewBox="0 0 24 24" 
            fill="none" 
            stroke="currentColor" 
            strokeWidth="2.5" 
            strokeLinecap="round" 
            strokeLinejoin="round"
            style={{ transform: isCollapsed ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.2s ease' }}
          >
            <polyline points="18 15 12 9 6 15" />
          </svg>
        </button>
      </div>

      {/* Monospace formatted telemetry activity rows */}
      {!isCollapsed && (
        <div className="stream-panel-events-list">
          {displayEvents.map((evt, idx) => (
            <div key={idx} className="stream-log-row">
              <span className="stream-log-time">{evt.time}</span>
              <span className="stream-log-tag">{evt.tag}</span>
              <span className="stream-log-desc">{evt.desc}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
