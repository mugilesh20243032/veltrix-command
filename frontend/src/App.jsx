import React, { useState, useEffect } from 'react';
import { AnimatePresence } from 'framer-motion';
import { Sidebar } from './components/layout/Sidebar';
import { TopBar } from './components/layout/TopBar';
import { CommandPalette } from './components/layout/CommandPalette';
import { CommandCenter } from './components/command/CommandCenter';
import { SttTraceModal } from './components/command/SttTraceModal';
import { AgentNetwork } from './components/agents/AgentNetwork';
import { TelemetryDashboard } from './components/telemetry/TelemetryDashboard';
import { TelemetryStream } from './components/telemetry/TelemetryStream';
import { TaskCenter } from './components/tasks/TaskCenter';
import { MemoryVault } from './components/memory/MemoryVault';
import { CouncilBriefings } from './components/council/CouncilBriefings';
import { ErrorBoundary } from './components/common';
import { CyberPage } from './components/cyber/CyberPage';
import { BootSequence } from './components/cyber/BootSequence';
import { FxLayer } from './fx/FxLayer';
import { HandoffOverlay } from './components/cyber/HandoffOverlay';
import { EventTicker } from './components/cyber/EventTicker';
import { RunProgressPopup } from './components/runs/RunProgressPopup';
import { ApprovalModal } from './components/runs/ApprovalModal';
import { useRunEvents } from './hooks/useRunEvents';

import { useWebSocket } from './hooks/useWebSocket';
import { useTelemetry } from './hooks/useTelemetry';
import { useAgents } from './hooks/useAgents';
import { useTasks } from './hooks/useTasks';
import { useVoice } from './hooks/useVoice';

export default function App() {
  // Navigation & Shell State
  const [activeTab, setActiveTab] = useState('command'); // 'command' | 'agents' | 'telemetry' | 'tasks' | 'memory' | 'council'
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [isLiveStreamOpen, setIsLiveStreamOpen] = useState(false);
  const [isSttModalOpen, setIsSttModalOpen] = useState(false);
  const [isCmdPaletteOpen, setIsCmdPaletteOpen] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [booted, setBooted] = useState(() => {
    try {
      return window.sessionStorage.getItem('veltrix.booted') === '1' && !window.location.search.includes('boot');
    } catch (_) { return false; }
  });
  const finishBoot = () => {
    try { window.sessionStorage.setItem('veltrix.booted', '1'); } catch (_) { /* ignore */ }
    setBooted(true);
  };

  // Subscriptions & Data
  const { telemetryData, events, isConnected } = useWebSocket();
  const telemetry = useTelemetry(telemetryData);
  const hasGpu = Boolean(telemetry?.gpu && typeof telemetry.gpu === 'object');
  const { latestRun } = useRunEvents();
  const lastHandoff = latestRun?.handoffs?.length ? latestRun.handoffs[latestRun.handoffs.length - 1] : null;
  const handoffEvent = lastHandoff ? { key: `${latestRun.id}:${lastHandoff.seq}`, from: lastHandoff.from, to: lastHandoff.to } : null;

  const {
    agents,
    filteredAgents,
    loading: agentsLoading,
    selectedDept,
    setSelectedDept,
    searchQuery,
    setSearchQuery,
    inspectedAgent,
    setInspectedAgent,
    refreshAgents
  } = useAgents();

  const {
    tasks,
    filteredTasks,
    filterStatus,
    setFilterStatus,
    createTask,
    deleteTask,
    clearAllTasks,
    refreshTasks
  } = useTasks();

  const voice = useVoice({
    hasGpu,
    onAfterProcess: () => {
      refreshAgents();
      refreshTasks();
    }
  });

  // Global Keyboard Shortcuts (Ctrl+K, Escape)
  useEffect(() => {
    const handleKeyDown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
        e.preventDefault();
        setIsCmdPaletteOpen(prev => !prev);
      } else if (e.key === 'Escape') {
        setIsCmdPaletteOpen(false);
        setIsSttModalOpen(false);
        setInspectedAgent(null);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [setInspectedAgent]);

  return (
    <div className="app-shell">
      {/* 1. SIDEBAR NAVIGATION */}
      <Sidebar 
        activeTab={activeTab}
        onSelectTab={(tab) => { setActiveTab(tab); setMobileNavOpen(false); }}
        isMobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
        isCollapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed(prev => !prev)}
        agentCount={agents.length}
        taskCount={tasks.length}
        audioLevel={voice.audioLevel}
      />

      {/* 2. MAIN CONTENT REGION */}
      <div className="main-content-area">
        {/* Top Status Bar */}
        <TopBar 
          activeTab={activeTab}
          telemetry={telemetry}
          connectedAgent={voice.connectedAgent}
          onOpenAgents={() => setActiveTab('agents')}
          onOpenSttTrace={() => setIsSttModalOpen(true)}
          onToggleLiveStream={() => setIsLiveStreamOpen(prev => !prev)}
          isLiveStreamOpen={isLiveStreamOpen}
          eventCount={events.length}
          onOpenCmdPalette={() => setIsCmdPaletteOpen(true)}
          onToggleMobileNav={() => setMobileNavOpen((open) => !open)}
        />

        {/* Dynamic Route Viewport */}
        <main className="content-viewport">
          <AnimatePresence mode="wait" initial={false}>
            <CyberPage key={activeTab}>
              <ErrorBoundary>
              {activeTab === 'command' && (
                <CommandCenter
                  connectedAgent={voice.connectedAgent}
                  voiceState={voice.voiceState}
                  pipelineStage={voice.pipelineStage}
                  liveCaption={voice.liveCaption}
                  messages={voice.messages}
                  toggleListening={voice.toggleListening}
                  stopSpeaking={voice.stopSpeaking}
                  handleProcessInput={voice.handleProcessInput}
                  recommendedAgents={voice.recommendedAgents}
                  switchAgentHandoff={voice.switchAgentHandoff}
                  handleResetSession={voice.handleResetSession}
                  onOpenSttModal={() => setIsSttModalOpen(true)}
                  onOpenAgents={() => setActiveTab('agents')}
                  agents={agents}
                  agentCount={agents.length}
                  isAutoListenActive={voice.isAutoListenActive}
                  audioLevel={voice.audioLevel}
                />
              )}

              {activeTab === 'agents' && (
                <AgentNetwork 
                  agents={agents}
                  filteredAgents={filteredAgents}
                  loading={agentsLoading}
                  selectedDept={selectedDept}
                  onSelectDept={setSelectedDept}
                  searchQuery={searchQuery}
                  onChangeSearch={setSearchQuery}
                  connectedAgent={voice.connectedAgent}
                  onConnectAgent={(agKey) => {
                    voice.switchAgentHandoff(agKey);
                    setActiveTab('command');
                  }}
                  inspectedAgent={inspectedAgent}
                  onInspectAgent={setInspectedAgent}
                  onCloseInspect={() => setInspectedAgent(null)}
                />
              )}

              {activeTab === 'telemetry' && (
                <TelemetryDashboard telemetry={telemetry} />
              )}

              {activeTab === 'tasks' && (
                <TaskCenter 
                  tasks={tasks}
                  filteredTasks={filteredTasks}
                  filterStatus={filterStatus}
                  onSelectFilter={setFilterStatus}
                  onCreateTask={createTask}
                  onDeleteTask={deleteTask}
                  onClearAllTasks={clearAllTasks}
                  agents={agents}
                />
              )}

              {activeTab === 'memory' && (
                <MemoryVault />
              )}

              {activeTab === 'council' && (
                <CouncilBriefings />
              )}
              </ErrorBoundary>
            </CyberPage>
          </AnimatePresence>
        </main>

        <EventTicker events={events} connected={isConnected} />
      </div>

      {/* 3. SLIDE-OUT ACTIVITY STREAM DRAWER */}
      <TelemetryStream 
        isOpen={isLiveStreamOpen}
        onClose={() => setIsLiveStreamOpen(false)}
        events={events}
      />

      {/* 4. STT DIAGNOSTICS TRACE MODAL */}
      <SttTraceModal 
        isOpen={isSttModalOpen}
        onClose={() => setIsSttModalOpen(false)}
        sttTrace={voice.sttTrace}
      />

      {/* 5. GLOBAL COMMAND PALETTE */}
      <CommandPalette 
        isOpen={isCmdPaletteOpen}
        onClose={() => setIsCmdPaletteOpen(false)}
        onNavigate={setActiveTab}
        agents={agents}
        onSwitchAgent={voice.switchAgentHandoff}
      />

      {/* 6. GLOBAL FX OVERLAY + BOOT SCREEN */}
      <HandoffOverlay connectedAgent={voice.connectedAgent} agents={agents} handoff={handoffEvent} />
      <RunProgressPopup compact={activeTab === 'command'} />
      <ApprovalModal pending={voice.pendingApproval} onResolve={voice.resolveApproval} />
      <FxLayer />
      {!booted && <BootSequence agentCount={agents.length} socketConnected={isConnected} onComplete={finishBoot} />}
    </div>
  );
}
