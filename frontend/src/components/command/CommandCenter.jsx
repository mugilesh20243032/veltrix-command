import React from 'react';
import { ExecutionPipeline } from './ExecutionPipeline';
import { MayaVoiceCore } from './MayaVoiceCore';
import { LiveTranscript } from './LiveTranscript';
import { VoiceControls } from './VoiceControls';
import { SpecialistRecommendations } from './SpecialistRecommendations';
import { CommandLiveStream } from './CommandLiveStream';

export function CommandCenter({
  connectedAgent = 'maya',
  activeSpeaker,
  voiceState = 'idle',
  pipelineStage = 1,
  liveCaption,
  highlightWordIdx,
  messages = [],
  toggleListening,
  stopSpeaking,
  handleProcessInput,
  recommendedAgents = [],
  switchAgentHandoff,
  handleResetSession,
  onOpenSttModal,
  agentCount = 38,
  events = [],
  onOpenLiveStream,
  isAutoListenActive = false,
  audioLevel = 0
}) {
  const safeAgent = typeof connectedAgent === 'string' ? connectedAgent : (connectedAgent && connectedAgent.name ? String(connectedAgent.name) : 'maya');
  const initial = (safeAgent || 'M').slice(0, 1).toUpperCase();

  const getGreeting = () => {
    const hour = new Date().getHours();
    let timeGreeting = 'Good day';
    if (hour >= 5 && hour < 12) timeGreeting = 'Good morning';
    else if (hour >= 12 && hour < 17) timeGreeting = 'Good afternoon';
    else if (hour >= 17 && hour < 22) timeGreeting = 'Good evening';
    else timeGreeting = 'Operating late';

    const displayName = safeAgent.charAt(0).toUpperCase() + safeAgent.slice(1);
    return `${timeGreeting}, I'm ${displayName}.`;
  };

  return (
    <div className="command-center-aerospace-stage">
      {/* 3-Column Tactical Command Grid */}
      <div className="command-stage-trio">
        {/* Left Column: Greeting, Maya Dialogue Card, Mode Actions & Prompt Input */}
        <div className="command-column hero-column">
          <div className="command-greeting-block">
            <h1 className="command-hero-title">{getGreeting()}</h1>
            <p className="command-hero-sub">
              Your AI command interface is active. Speak, type, or choose a specialist.
            </p>
          </div>

          {/* Maya Speech Bubble Dialogue Card */}
          <div className="maya-speech-card">
            <div className="speech-card-indicator">
              <span className="speech-pulsing-dot"></span>
              <span className="speech-sender">{safeAgent.toUpperCase()} ORCHESTRATOR</span>
            </div>
            <p className="speech-card-text">
              I can help you analyze data, control agents, monitor hardware, access memory, and execute complex tasks. What would you like to do today?
            </p>
          </div>

          {/* Controls: Mode Buttons, Search Input with Circular Send, Suggestion Pills */}
          <VoiceControls 
            voiceState={voiceState}
            onToggleListening={toggleListening}
            onStopSpeaking={stopSpeaking}
            onOpenSttModal={onOpenSttModal}
            onResetSession={handleResetSession}
            onSubmitText={handleProcessInput}
            connectedAgent={connectedAgent}
          />
        </div>

        {/* Center Column: Maya Live Voice Core & Organic Waveform */}
        <div className="command-column presence-column">
          <MayaVoiceCore 
            voiceState={voiceState}
            onToggleListening={toggleListening}
            connectedAgent={connectedAgent}
            agentInitial={initial}
            isAutoListenActive={isAutoListenActive}
            audioLevel={audioLevel}
          />
        </div>

        {/* Right Column: Execution Pipeline & Live Activity Stream */}
        <div className="command-column pipeline-column">
          <ExecutionPipeline 
            pipelineStage={pipelineStage} 
            voiceState={voiceState} 
          />
          <CommandLiveStream 
            events={events}
            onOpenFullDrawer={onOpenLiveStream}
          />
        </div>
      </div>

      {/* Collapsible Live Transcript Drawer (Bottom of Stage matching reference design) */}
      <div className="command-stage-transcript-area">
        <LiveTranscript 
          messages={messages}
          liveCaption={liveCaption}
          voiceState={voiceState}
        />
      </div>

      {/* Specialist Recommendations Handoff Carousel */}
      {recommendedAgents.length > 0 && (
        <div className="command-stage-bottom">
          <SpecialistRecommendations 
            recommendedAgents={recommendedAgents} 
            onSelectSpecialist={switchAgentHandoff} 
          />
        </div>
      )}
    </div>
  );
}
