import React, { useState } from 'react';

/** One bar: microphone, text input, send. Everything else lives elsewhere. */
export function Composer({
  voiceState = 'idle', onToggleListening, onStopSpeaking, onSubmitText, agentName = 'Maya', isAutoListenActive = false,
}) {
  const [text, setText] = useState('');
  const isListening = voiceState === 'listening' || voiceState === 'speech_detected';
  const isSpeaking = voiceState === 'speaking';
  const isBusy = voiceState === 'reasoning' || voiceState === 'executing';

  const submit = (e) => {
    e.preventDefault();
    const value = text.trim();
    if (!value || isBusy) return;
    onSubmitText(value);
    setText('');
  };

  return (
    <form className={`console-composer ${isListening ? 'is-listening' : ''} ${isBusy ? 'is-busy' : ''}`} onSubmit={submit}>
      <span className="cp-bracket cp-bracket-tl" />
      <span className="cp-bracket cp-bracket-br" />

      <button
        type="button"
        className={`cx-mic ${isListening ? 'on' : ''}`}
        onClick={onToggleListening}
        aria-pressed={isListening}
        aria-label={isListening ? 'Stop listening' : `Speak to ${agentName}`}
        title={isListening ? 'Click to stop listening' : `Speak to ${agentName}`}
      >
        <i className="cx-mic-ring" /><i className="cx-mic-ring r2" />
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
          <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
          <line x1="12" y1="19" x2="12" y2="22" />
        </svg>
      </button>

      <input
        className="cx-input"
        type="text"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={isBusy ? 'Working on it…' : isListening ? 'Listening… or type here' : `Message ${agentName}…`}
        aria-label={`Message ${agentName}`}
        autoComplete="off"
      />

      {isAutoListenActive && <span className="cx-auto" title="Hands-free listening is on">AUTO</span>}
      {isSpeaking && (
        <button type="button" className="cx-stop" onClick={onStopSpeaking} title="Stop the spoken reply">■ STOP</button>
      )}

      <button type="submit" className="cx-send" disabled={!text.trim() || isBusy} aria-label="Send message" title="Send (Enter)">
        SEND
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <line x1="5" y1="12" x2="19" y2="12" /><polyline points="12 5 19 12 12 19" />
        </svg>
      </button>
    </form>
  );
}
