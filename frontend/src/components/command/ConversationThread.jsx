import React, { useEffect, useRef } from 'react';
import { motion } from 'framer-motion';
import { AgentAvatar } from '../cyber/AgentAvatar';
import { agentKey } from '../../utils/agentKey';
import { useRunEvents } from '../../hooks/useRunEvents';
import { ToolActivity } from '../runs/ToolActivity';
import { RunSummary } from '../runs/RunSummary';

export const PROMPT_CARDS = [
  { title: 'Check GPU status', hint: 'VRAM, temperature and CUDA', prompt: 'Check GPU status' },
  { title: 'Find relevant memories', hint: 'Search the vector vault', prompt: 'Find relevant memories' },
  { title: 'Summarize my latest research', hint: 'Aria and Scholar can help', prompt: 'Summarize my latest research' },
  { title: 'Create a task', hint: 'Dispatch work to a specialist', prompt: 'Create a task' },
];

/** The assistant tags replies with "[emotion: …]" for the voice engine; users should never see it. */
const IDLE_CAPTION = /ready for (voice )?instructions|^listening/i;

export const cleanMessageText = (value) => {
  const raw = typeof value === 'object' && value !== null ? JSON.stringify(value) : String(value ?? '');
  return raw.replace(/\[emotion:\s*[^\]]+\]/gi, '').trim();
};

function Message({ msg, agents }) {
  if (msg.role === 'system') {
    return <div className="msg-system"><span>{cleanMessageText(msg.text).toUpperCase()}</span></div>;
  }
  const isUser = msg.role === 'user' || msg.sender === 'user';
  const text = cleanMessageText(msg.text ?? msg.content);
  if (!text) return null;

  if (isUser) {
    return (
      <motion.div className="msg msg-user" initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }}>
        <div className="msg-body">
          <span className="msg-name">YOU</span>
          <div className="msg-bubble">{text}</div>
        </div>
      </motion.div>
    );
  }

  const key = String(msg.agent || msg.speaker || 'maya').toLowerCase();
  const agent = agents.find((a) => agentKey(a) === key);
  return (
    <motion.div className="msg msg-agent" initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }}>
      <AgentAvatar agent={agent || key} size={40} />
      <div className="msg-body">
        <span className="msg-name">{(agent?.name || key).toUpperCase()}</span>
        <div className="msg-bubble">{text}</div>
        {msg.runId && <RunSummary runId={msg.runId} />}
      </div>
    </motion.div>
  );
}

/**
 * The conversation itself. With no messages it shows a calm welcome with a few starting points
 * (never invented demo messages). While the agent works it shows a typing indicator.
 */
export function ConversationThread({
  messages = [], liveCaption = '', voiceState = 'idle', agents = [], agent, agentName = 'Maya',
  greeting, recommended = [], onPrompt, onSelectSpecialist, stageText,
}) {
  const endRef = useRef(null);
  const { activeRun } = useRunEvents();
  const isListening = voiceState === 'listening' || voiceState === 'speech_detected';
  const isWorking = voiceState === 'reasoning' || voiceState === 'executing';
  const isEmpty = messages.length === 0 && !isListening;
  // Interim speech-to-text is only meaningful while the mic is open; idle placeholders and the spoken
  // reply echoed back into the caption must not appear as something you said.
  const caption = isListening && liveCaption && !IDLE_CAPTION.test(liveCaption) ? cleanMessageText(liveCaption) : '';

  useEffect(() => {
    if (endRef.current && typeof endRef.current.scrollIntoView === 'function') {
      endRef.current.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [messages.length, caption, isWorking, recommended.length, activeRun?.tools.length]);

  return (
    <div className="console-thread" role="log" aria-live="polite" aria-label="Conversation">
      <div className="thread-inner">
        {isEmpty && (
          <div className="thread-empty">
            <AgentAvatar agent={agent || agentName.toLowerCase()} size={112} active />
            <h1 className="empty-title">{greeting}</h1>
            <p className="empty-sub">Speak, type, or start from one of these.</p>
            <div className="prompt-grid">
              {PROMPT_CARDS.map((card) => (
                <button key={card.title} type="button" className="prompt-card" onClick={() => onPrompt && onPrompt(card.prompt)}>
                  <b>{card.title}</b>
                  <span>{card.hint}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg, i) => <Message key={i} msg={msg} agents={agents} />)}

        {isListening && (
          <div className="msg msg-user msg-ghost">
            <div className="msg-body">
              <span className="msg-name">YOU · LISTENING</span>
              <div className="msg-bubble">
                {caption || <span className="typing-dots"><i /><i /><i /></span>}
              </div>
            </div>
          </div>
        )}

        {isWorking && (
          <div className="msg msg-agent msg-ghost">
            <AgentAvatar agent={agent || agentName.toLowerCase()} size={40} />
            <div className="msg-body">
              <span className="msg-name">{agentName.toUpperCase()}</span>
              <div className="msg-bubble">
                <span className="typing-dots"><i /><i /><i /></span>
                {(activeRun?.stage?.label || stageText) && <span className="typing-stage">{activeRun?.stage?.label || stageText}</span>}
              </div>
              {activeRun && <div className="thread-run"><ToolActivity run={activeRun} /></div>}
            </div>
          </div>
        )}

        {recommended.length > 0 && (
          <div className="thread-recs" aria-label="Suggested specialists">
            <span className="thread-recs-label">SUGGESTED SPECIALISTS</span>
            <div className="thread-recs-row">
              {recommended.slice(0, 3).map((item, i) => {
                const isObj = typeof item === 'object' && item !== null;
                const key = String(isObj ? (item.agent_key || item.key || item.name) : item || '').toLowerCase();
                const found = agents.find((a) => agentKey(a) === key);
                const name = (isObj ? item.name : null) || found?.name || key;
                return (
                  <button key={key || i} type="button" className="thread-rec" onClick={() => onSelectSpecialist && onSelectSpecialist(item)}>
                    <AgentAvatar agent={found || key} size={38} />
                    <span><b>{name}</b><em>{(isObj && item.role) || found?.role || 'Specialist'}</em></span>
                    <i>CONNECT ▸</i>
                  </button>
                );
              })}
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>
    </div>
  );
}
