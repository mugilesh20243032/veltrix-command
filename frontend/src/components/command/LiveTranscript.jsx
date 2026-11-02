import React, { useState, useEffect, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';

export function LiveTranscript({
  messages = [],
  liveCaption = '',
  voiceState = 'idle',
  onClose
}) {
  const [isExpanded, setIsExpanded] = useState(false);
  const [isPinned, setIsPinned] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);
  const scrollRef = useRef(null);

  const isListening = voiceState === 'listening';
  const isSpeaking = voiceState === 'speaking';
  const isOpen = isExpanded || isPinned;

  // Auto-scroll to bottom when new messages arrive
  useEffect(() => {
    if (autoScroll && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, liveCaption, autoScroll, isOpen]);

  // Default demonstration messages matching the reference design if none are loaded yet
  const displayMessages = messages.length > 0 ? messages : [
    { sender: 'user', text: 'Analyze my current GPU usage and summarize the status.', timestamp: '19:42:41' },
    { sender: 'maya', text: "I'll check the latest GPU telemetry and provide a summary...", timestamp: '19:42:42' }
  ];

  return (
    <div 
      className={`live-transcript-drawer ${isOpen ? 'expanded' : 'collapsed'}`}
      onMouseEnter={() => setIsExpanded(true)}
      onMouseLeave={() => {
        if (!isPinned) setIsExpanded(false);
      }}
    >
      {/* Drawer Top Handle Bar */}
      <div 
        className="transcript-header-bar"
        onClick={() => setIsPinned(!isPinned)}
        title={isPinned ? 'Unpin transcript drawer' : 'Click to pin / unpin drawer'}
      >
        <div className="transcript-header-left">
          {/* Audio Wave Icon */}
          <div className="transcript-live-wave-icon">
            <span className="wave-line wl-1" />
            <span className="wave-line wl-2" />
            <span className="wave-line wl-3" />
          </div>
          <span className="transcript-title-text">Live Transcript</span>
          <span className="transcript-sub-hint">(Hover to view)</span>
        </div>

        {/* Center Expand Chevron */}
        <div className="transcript-expand-chevron">
          <svg 
            width="14" 
            height="14" 
            viewBox="0 0 24 24" 
            fill="none" 
            stroke="currentColor" 
            strokeWidth="2.5" 
            strokeLinecap="round" 
            strokeLinejoin="round"
            style={{ transform: isOpen ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.2s ease' }}
          >
            <polyline points="18 15 12 9 6 15" />
          </svg>
        </div>

        {/* Right Controls: Auto-scroll Switch & Close */}
        <div className="transcript-header-right" onClick={e => e.stopPropagation()}>
          <label className="auto-scroll-label" title="Toggle automatic scrolling">
            <span>Auto-scroll</span>
            <input 
              type="checkbox" 
              checked={autoScroll} 
              onChange={e => setAutoScroll(e.target.checked)}
              className="auto-scroll-checkbox"
            />
            <span className="auto-scroll-slider" />
          </label>

          <button 
            type="button" 
            className="transcript-close-btn"
            onClick={(e) => {
              e.stopPropagation();
              setIsPinned(false);
              setIsExpanded(false);
              if (onClose) onClose();
            }}
            title="Close transcript"
          >
            ✕
          </button>
        </div>
      </div>

      {/* Expandable Transcript Body Panel */}
      <AnimatePresence>
        {isOpen && (
          <motion.div 
            className="transcript-body-content"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}
          >
            <div className="transcript-content-grid">
              {/* Left Side: Message History Thread */}
              <div className="transcript-messages-column" ref={scrollRef}>
                {displayMessages.map((msg, i) => {
                  const isUser = msg.sender === 'user' || msg.role === 'user';
                  const time = msg.timestamp || msg.time || new Date().toLocaleTimeString();
                  const senderName = isUser ? 'You' : (msg.agent ? String(msg.agent).toUpperCase() : 'MAYA');
                  const rawString = typeof (msg.text || msg.content) === 'object'
                    ? JSON.stringify(msg.text || msg.content)
                    : String(msg.text || msg.content || '');
                  const textContent = rawString.replace(/\[emotion:\s*[^\]]+\]/gi, '').trim();

                  return (
                    <div key={i} className={`transcript-message-item ${isUser ? 'user-item' : 'maya-item'}`}>
                      <span className="message-bullet-dot" />
                      <span className="message-sender-tag">{senderName}</span>
                      <span className="message-timestamp">{time}</span>
                      <span className="message-body-text">{textContent}</span>
                    </div>
                  );
                })}

                {/* Active Live Acoustic Streaming Line */}
                {(isListening || liveCaption) && (
                  <div className="transcript-message-item active-listening-item">
                    <span className="message-bullet-dot listening-dot" />
                    <span className="listening-mic-icon">🎙️</span>
                    <span className="message-body-text italic">
                      {liveCaption ? liveCaption.replace(/\[emotion:\s*[^\]]+\]/gi, '').trim() : 'Listening...'}
                    </span>
                  </div>
                )}
              </div>

              {/* Right Side: Real-Time Speech Waveform Monitor */}
              <div className="transcript-waveform-column">
                <div className="stt-waveform-monitor">
                  {Array.from({ length: 28 }).map((_, idx) => (
                    <div 
                      key={idx}
                      className={`stt-wave-bar ${isListening || isSpeaking ? 'active' : ''}`}
                      style={{
                        animationDelay: `${(idx % 7) * 0.1}s`,
                        height: isListening 
                          ? `${Math.sin(idx * 0.4) * 14 + 18}px` 
                          : `${Math.sin(idx * 0.2) * 6 + 10}px`
                      }}
                    />
                  ))}
                </div>
                <span className="stt-waveform-caption">Real-time speech-to-text</span>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
