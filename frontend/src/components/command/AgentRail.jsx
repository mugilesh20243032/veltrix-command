import React from 'react';
import { AgentAvatar } from '../cyber/AgentAvatar';
import { PIPELINE_STAGES } from '../../config/pipelineStages';

/** Slim side rail: who you are talking to, and where the current request is in the pipeline. */
export function AgentRail({ agent, agentName, pipelineStage = 1, voiceState = 'idle', agentCount = 0, onOpenAgents }) {
  const working = voiceState !== 'idle';
  return (
    <aside className="console-rail" aria-label="Active agent and pipeline">
      <section className="rail-card rail-agent">
        <span className="cp-bracket cp-bracket-tl" /><span className="cp-bracket cp-bracket-br" />
        <div className="rail-agent-top">
          <AgentAvatar agent={agent || agentName.toLowerCase()} size={64} active />
          <div className="rail-agent-meta">
            <span className="rail-label">CONNECTED</span>
            <b className="rail-agent-name">{agentName}</b>
            <span className="rail-agent-role">{agent?.role || 'Central AI Companion'}</span>
          </div>
        </div>
        {agent?.department && <span className="rail-chip">{agent.department}</span>}
        <button type="button" className="rail-link" onClick={onOpenAgents}>
          BROWSE {agentCount || ''} SPECIALISTS ▸
        </button>
      </section>

      <section className="rail-card rail-pipeline">
        <span className="cp-bracket cp-bracket-tl" /><span className="cp-bracket cp-bracket-br" />
        <div className="rail-pipeline-head">
          <span className="rail-label">PIPELINE</span>
          <span className={`rail-state ${working ? 'live' : ''}`}>{working ? 'ACTIVE' : 'IDLE'}</span>
        </div>
        <ol className="stepper">
          {PIPELINE_STAGES.map((stage) => {
            const status = !working ? 'pending' : pipelineStage === stage.stageNum ? 'active' : pipelineStage > stage.stageNum ? 'done' : 'pending';
            return (
              <li key={stage.stageNum} className={`step ${status}`} title={stage.detail}>
                <i className="step-node">{status === 'done' ? '✓' : stage.stageNum}</i>
                <div className="step-text">
                  <span className="step-name">{stage.name}</span>
                  {status === 'active' && <span className="step-desc">{stage.activeDesc}</span>}
                </div>
              </li>
            );
          })}
        </ol>
      </section>
    </aside>
  );
}
