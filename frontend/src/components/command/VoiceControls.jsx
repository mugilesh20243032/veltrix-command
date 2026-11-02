import React, { useState } from 'react';

const SUGGESTION_PROMPTS = [
  'Summarize my latest research',
  'Check GPU status',
  'Create a task',
  'Find relevant memories',
  'List available specialists'
];

export function VoiceControls({
  voiceState,
  onToggleListening,
  onStopSpeaking,
  onOpenSttModal,
  onResetSession,
  onSubmitText,
  connectedAgent = 'maya'
}) {
  const [textInput, setTextInput] = useState('');
  const isListening = voiceState === 'listening';
  const isSpeaking = voiceState === 'speaking';
  const isProcessing = voiceState === 'reasoning' || voiceState === 'executing';

  const handleSubmit = (e) => {
    e.preventDefault();
    if (textInput.trim()) {
      onSubmitText(textInput.trim());
      setTextInput('');
    }
  };

  const handlePromptClick = (prompt) => {
    onSubmitText(prompt);
  };

  const safeAgent = typeof connectedAgent === 'string' ? connectedAgent : (connectedAgent && connectedAgent.name ? String(connectedAgent.name) : 'maya');

  return (
    <div className="command-controls-block">
      {/* Action Buttons */}
      <div className="command-mode-row">
        {isSpeaking && (
          <button 
            className="command-mode-btn speaking" 
            onClick={onStopSpeaking}
            title="Silence active agent speech"
          >
            <span className="mode-btn-icon">🔇</span>
            <span>Stop Speech</span>
          </button>
        )}

        <button 
          className="command-mode-btn"
          onClick={onResetSession} 
          title="Reset session and restore routing back to Maya"
        >
          <span className="mode-btn-icon">🔄</span>
          <span>New Session</span>
        </button>

        <button 
          className="command-mode-btn secondary"
          onClick={onOpenSttModal}
          title="Inspect local Faster-Whisper diagnostic trace"
        >
          <span className="mode-btn-icon">🔬</span>
          <span>STT Trace</span>
        </button>
      </div>

      {/* Input query field with circular amber send button and processing scanline */}
      <form className="command-input-form" onSubmit={handleSubmit}>
        <div className={`command-input-wrapper ${isProcessing ? 'processing' : ''} ${isListening ? 'listening' : ''}`}>
          {isProcessing && <div className="command-scanline-laser" />}
          
          <input 
            type="text" 
            className="command-search-input"
            placeholder={
              isProcessing 
                ? 'Processing neural command flow...'
                : `Ask ${safeAgent.toUpperCase()} or type a command... (e.g. 'Route to Byte', 'GPU status')`
            }
            value={textInput}
            onChange={e => setTextInput(e.target.value)}
          />
          <button 
            type="submit" 
            className="btn-circle-send"
            title="Send Instruction"
            disabled={!textInput.trim() || isProcessing}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <line x1="5" y1="12" x2="19" y2="12"></line>
              <polyline points="12 5 19 12 12 19"></polyline>
            </svg>
          </button>
        </div>
      </form>

      {/* 5 Suggestion Prompt Pills */}
      <div className="suggestion-pills-container">
        {SUGGESTION_PROMPTS.map((prompt, idx) => (
          <button 
            key={idx} 
            className="suggestion-pill"
            onClick={() => handlePromptClick(prompt)}
            type="button"
          >
            {prompt}
          </button>
        ))}
      </div>
    </div>
  );
}
