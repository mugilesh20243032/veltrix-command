import React from 'react';
import { ConversationThread } from './ConversationThread';
import { Composer } from './Composer';
import { AgentRail } from './AgentRail';
import { PIPELINE_STAGES, voiceStateLabel } from '../../config/pipelineStages';
import { agentKey } from '../../utils/agentKey';
import { useRunEvents } from '../../hooks/useRunEvents';
import { pipelineStageOf } from '../../utils/runReducer';

const greetingFor = (hour) => {
  if (hour >= 5 && hour < 12) return 'Good morning';
  if (hour >= 12 && hour < 17) return 'Good afternoon';
  if (hour >= 17 && hour < 22) return 'Good evening';
  return 'Operating late';
};

export function CommandCenter({
  connectedAgent = 'maya',
  voiceState = 'idle',
  pipelineStage = 1,
  liveCaption,
  messages = [],
  toggleListening,
  stopSpeaking,
  handleProcessInput,
  recommendedAgents = [],
  switchAgentHandoff,
  handleResetSession,
  onOpenSttModal,
  onOpenAgents,
  agents = [],
  agentCount = 38,
  isAutoListenActive = false,
  audioLevel = 0,
}) {
  const key = String(typeof connectedAgent === 'string' ? connectedAgent : (connectedAgent?.agent_key || connectedAgent?.name || 'maya')).toLowerCase();
  const agent = agents.find((a) => agentKey(a) === key);
  const agentName = agent?.name || key.charAt(0).toUpperCase() + key.slice(1);
  const greeting = `${greetingFor(new Date().getHours())}, I'm ${agentName}.`;

  // While a run is live its real events decide where we are; otherwise fall back to the voice hook's stage.
  const { activeRun } = useRunEvents();
  const livePipelineStage = pipelineStageOf(activeRun) ?? pipelineStage;
  const stage = PIPELINE_STAGES.find((s) => s.stageNum === livePipelineStage);

  return (
    <div className="console">
      <div className="console-stage">
        <header className={`console-presence state-${voiceState}`}>
          <span className="cx-pill"><i />{voiceStateLabel(voiceState, isAutoListenActive)}</span>
          <span className="presence-role">Talking to {agentName}{agent?.role ? ` · ${agent.role}` : ''}</span>
          <div className="presence-actions">
            <button type="button" className="cx-icon-btn" onClick={handleResetSession} title="Start a fresh conversation with Maya">
              NEW SESSION
            </button>
            <button type="button" className="cx-icon-btn" onClick={onOpenSttModal} title="Inspect the local speech-to-text trace">
              STT TRACE
            </button>
          </div>
        </header>

        <ConversationThread
          messages={messages}
          liveCaption={liveCaption}
          voiceState={voiceState}
          agents={agents}
          agent={agent}
          agentName={agentName}
          greeting={greeting}
          recommended={recommendedAgents}
          onPrompt={handleProcessInput}
          onSelectSpecialist={switchAgentHandoff}
          stageText={stage?.activeDesc}
        />

        <Composer
          voiceState={voiceState}
          onToggleListening={toggleListening}
          onStopSpeaking={stopSpeaking}
          onSubmitText={handleProcessInput}
          agentName={agentName}
          isAutoListenActive={isAutoListenActive}
        />
      </div>

      <AgentRail
        agent={agent}
        agentName={agentName}
        pipelineStage={livePipelineStage}
        voiceState={activeRun ? 'executing' : voiceState}
        agentCount={agentCount}
        onOpenAgents={onOpenAgents}
      />
    </div>
  );
}
