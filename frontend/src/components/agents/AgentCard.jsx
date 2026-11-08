import React from 'react';
import { agentKey } from '../../utils/agentKey';
import { AgentAvatar } from '../cyber/AgentAvatar';

export function AgentCard({ 
  agent, 
  isConnected = false, 
  onConnect, 
  onInspect,
  viewMode = 'grid'
}) {
  const capCount = (agent.capabilities || []).length;
  const level = agent.tier ? `Lv${agent.tier}` : `Lv${Math.min(4, Math.max(1, Math.floor((capCount + 2) / 1.5)))}`;

  if (viewMode === 'list') {
    return (
      <div 
        className={`agent-roster-list-item ${isConnected ? 'connected-active' : ''}`}
        onClick={() => onInspect(agent)}
      >
        <div className="agent-avatar-circle">
          <AgentAvatar agent={agent} size={viewMode === 'list' ? 44 : 56} active={isConnected} />
        </div>
        <div className="agent-list-meta">
          <div className="agent-card-name-row">
            <span className="agent-card-name">{agent.name || agent.id}</span>
            <span className="agent-autonomy-badge">{level}</span>
            <span className="agent-online-pill">
              <span className="online-heartbeat-dot" /> Online
            </span>
          </div>
          <div className="agent-card-dept">{agent.department || 'Central Operations'}</div>
        </div>
        <div className="agent-list-role">{agent.role}</div>
        <div className="agent-capabilities-row">
          {(agent.capabilities || []).slice(0, 3).map((c, idx) => (
            <span key={idx} className="capability-pill">{c}</span>
          ))}
        </div>
        <div className="agent-list-actions" onClick={e => e.stopPropagation()}>
          <button 
            className="btn-primary"
            style={{ padding: '6px 14px', fontSize: '0.76rem' }}
            onClick={() => onConnect(agentKey(agent))}
          >
            Connect & Speak
          </button>
        </div>
      </div>
    );
  }

  return (
    <div 
      className={`agent-roster-card ${isConnected ? 'connected-active' : ''}`}
      role="button"
      tabIndex={0}
      aria-label={`Open profile of ${agent.name || agentKey(agent)}`}
      onClick={() => onInspect(agent)}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onInspect(agent); } }}
    >
      <div className="agent-card-top">
        <div className="agent-avatar-circle">
          <AgentAvatar agent={agent} size={viewMode === 'list' ? 44 : 56} active={isConnected} />
        </div>
        <div className="agent-card-info">
          <div className="agent-card-name-row">
            <span className="agent-card-name">{agent.name || agent.id}</span>
            <span className="agent-autonomy-badge">{level}</span>
          </div>
          <div className="agent-card-dept">{agent.department || 'Central Operations'}</div>
        </div>
        <div className="agent-status-tag">
          {isConnected ? (
            <span className="agent-online-pill connected">
              <span className="online-heartbeat-dot connected" /> Active
            </span>
          ) : (
            <span className="agent-online-pill">
              <span className="online-heartbeat-dot" /> Online
            </span>
          )}
        </div>
      </div>

      <div className="agent-card-role">{agent.role}</div>

      <div className="agent-capabilities-row">
        {(agent.capabilities || []).slice(0, 3).map((c, idx) => (
          <span key={idx} className="capability-pill">{c}</span>
        ))}
      </div>

      <div className="agent-card-actions" onClick={e => e.stopPropagation()}>
        <button 
          className="talk-btn"
          onClick={() => onConnect(agentKey(agent))}
        >
          Connect & Speak
        </button>
        <button 
          className="inspect-btn"
          onClick={() => onInspect(agent)}
          title="Inspect Specialist Profile & Tools"
        >
          Profile
        </button>
      </div>
    </div>
  );
}
