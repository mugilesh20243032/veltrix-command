import React, { useState } from 'react';
import { agentKey } from '../../utils/agentKey';

export function CommandPalette({ 
  isOpen, 
  onClose, 
  onNavigate, 
  agents = [], 
  onSwitchAgent 
}) {
  const [query, setQuery] = useState('');

  if (!isOpen) return null;

  const defaultActions = [
    { label: 'Go to Command Center', icon: '⚡', action: () => onNavigate('command') },
    { label: `View Agent Network (${agents.length})`, icon: '🤖', action: () => onNavigate('agents') },
    { label: 'View Hardware Telemetry', icon: '📊', action: () => onNavigate('telemetry') },
    { label: 'Open Autonomous Task Center', icon: '📋', action: () => onNavigate('tasks') },
    { label: 'Search Memory Vault', icon: '🧠', action: () => onNavigate('memory') },
    { label: 'Open Council & Briefings', icon: '🏛️', action: () => onNavigate('council') }
  ];

  // Dynamic agent quick handoffs matching query
  const agentActions = agents
    .filter(a => !query || (a.name || a.id || '').toLowerCase().includes(query.toLowerCase()) || (a.role || '').toLowerCase().includes(query.toLowerCase()))
    .slice(0, 5)
    .map(a => ({
      label: `Connect to ${a.name || a.id} (${a.role || 'Specialist'})`,
      icon: '🔗',
      badge: a.department || 'Agent',
      action: () => {
        if (onSwitchAgent) onSwitchAgent(agentKey(a));
        onNavigate('command');
      }
    }));

  const filteredDefaults = defaultActions.filter(act => 
    !query || act.label.toLowerCase().includes(query.toLowerCase())
  );

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="cmd-palette-box" onClick={e => e.stopPropagation()}>
        <input 
          type="text" 
          className="cmd-palette-input"
          placeholder="Type a command or specialist name..."
          autoFocus
          value={query}
          onChange={e => setQuery(e.target.value)}
        />
        <div className="cmd-palette-results">
          {filteredDefaults.map((item, idx) => (
            <div 
              key={`def-${idx}`} 
              className="cmd-result-item" 
              onClick={() => { item.action(); onClose(); }}
            >
              <span>{item.icon} {item.label}</span>
              <kbd>Enter</kbd>
            </div>
          ))}

          {agentActions.length > 0 && (
            <>
              <div style={{ padding: '8px 12px 4px', fontSize: '0.68rem', fontWeight: 700, color: 'var(--text-muted)', letterSpacing: '0.06em' }}>
                SPECIALIST AGENTS
              </div>
              {agentActions.map((item, idx) => (
                <div 
                  key={`ag-${idx}`} 
                  className="cmd-result-item" 
                  onClick={() => { item.action(); onClose(); }}
                >
                  <span>{item.icon} {item.label}</span>
                  <kbd style={{ color: 'var(--brand-primary)' }}>{item.badge}</kbd>
                </div>
              ))}
            </>
          )}

          {filteredDefaults.length === 0 && agentActions.length === 0 && (
            <div style={{ padding: '24px 12px', textAlign: 'center', color: 'var(--text-muted)', fontSize: '0.82rem' }}>
              No commands or agents matched "{query}".
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
