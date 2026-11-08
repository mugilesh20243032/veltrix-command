import React from 'react';
import { Modal } from '../common';
import { agentKey } from '../../utils/agentKey';
import { AgentAvatar } from '../cyber/AgentAvatar';

export function AgentInspector({ agent, onClose, onConnectAndSpeak }) {
  if (!agent) return null;

  return (
    <Modal
      isOpen={Boolean(agent)}
      onClose={onClose}
      title={`Agent Profile: ${agent.name || agent.id}`}
      maxWidth="620px"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', fontSize: '0.84rem' }}>
        <div className="inspector-portrait-row">
          <AgentAvatar agent={agent} size={104} />
          <div className="inspector-portrait-meta">
            <div className="inspector-portrait-name">{agent.name || agentKey(agent)}</div>
            <div className="inspector-portrait-role">{agent.role}</div>
          </div>
        </div>
        <div>
          <strong>Department:</strong>{' '}
          <span style={{ color: 'var(--brand-primary)', fontWeight: 600 }}>{agent.department}</span>
        </div>
        
        <div>
          <strong>Role:</strong> {agent.role}
        </div>
        
        {agent.personality && (
          <div>
            <strong>Personality:</strong>{' '}
            <span style={{ color: 'var(--text-muted)' }}>{agent.personality}</span>
          </div>
        )}

        <div>
          <strong>Capabilities:</strong>
          <div style={{ display: 'flex', gap: '5px', flexWrap: 'wrap', marginTop: '6px' }}>
            {(agent.capabilities || []).map((c, i) => (
              <span key={i} className="capability-pill">{c}</span>
            ))}
          </div>
        </div>

        <div>
          <strong>Declared Tools:</strong>
          <div style={{ display: 'flex', gap: '5px', flexWrap: 'wrap', marginTop: '6px' }}>
            {(agent.tools || []).map((t, i) => (
              <span 
                key={i} 
                className="capability-pill" 
                style={{ borderColor: 'rgba(56,189,248,0.3)', color: 'var(--brand-primary)' }}
              >
                {t}
              </span>
            ))}
          </div>
        </div>

        {agent.system_prompt && (
          <div style={{ marginTop: '6px' }}>
            <strong>System Prompt:</strong>
            <pre style={{ 
              fontSize: '0.75rem', 
              color: 'var(--text-muted)', 
              whiteSpace: 'pre-wrap', 
              maxHeight: '140px', 
              overflowY: 'auto', 
              background: 'var(--surface-elevated)', 
              padding: '10px', 
              borderRadius: 'var(--radius-sm)', 
              border: '1px solid var(--border-subtle)', 
              marginTop: '6px',
              fontFamily: 'var(--font-mono)'
            }}>
              {agent.system_prompt}
            </pre>
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', marginTop: '14px' }}>
          <button className="btn-secondary" onClick={onClose}>Close</button>
          <button 
            className="btn-primary" 
            onClick={() => {
              if (onConnectAndSpeak) onConnectAndSpeak(agentKey(agent));
              onClose();
            }}
          >
            Connect & Speak
          </button>
        </div>
      </div>
    </Modal>
  );
}
