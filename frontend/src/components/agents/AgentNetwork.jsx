import React, { useState } from 'react';
import { AgentSearch, AgentFilters } from './AgentFilters';
import { AgentCard } from './AgentCard';
import { AgentInspector } from './AgentInspector';
import { AgentGraph } from '../cyber/AgentGraph';
import { EmptyState } from '../common';
import { agentKey } from '../../utils/agentKey';
import { byLevelDesc } from '../../utils/agentLevel';

export function AgentNetwork({
  agents = [],
  filteredAgents = [],
  loading = false,
  selectedDept = 'ALL',
  onSelectDept,
  searchQuery = '',
  onChangeSearch,
  connectedAgent = 'maya',
  onConnectAgent,
  inspectedAgent = null,
  onInspectAgent,
  onCloseInspect
}) {
  const [viewMode, setViewMode] = useState('grid'); // 'grid' | 'list' | 'topology'

  return (
    <div className="agent-network-container">
      {/* Network Header with Live Agent Count & Compact Topology Quick-Action */}
      <div className="agent-network-header-row">
        <div className="network-header-text">
          <div className="agent-network-title-group">
            <h1 className="section-main-title">Agent Network & Specialist Registry</h1>
            <div className="network-status-indicator">
              <span className="network-status-dot"></span>
              <span>{agents.length} agents online</span>
            </div>
          </div>
          <p className="section-main-desc">
            Explore and directly dispatch 38 autonomous neural specialists across central operations, engineering, intelligence, and business domains.
          </p>
        </div>

        {/* Compact, Sleek Topology Status Banner */}
        <div 
          className={`compact-topology-banner ${viewMode === 'topology' ? 'active-mode' : ''}`}
          onClick={() => setViewMode(viewMode === 'topology' ? 'grid' : 'topology')}
          title="Toggle Autonomous Neural Topology Map"
        >
          <div className="compact-topology-left">
            <div className="topology-badge-tag">
              <span className="topology-pulse-dot"></span>
              <span>AUTONOMOUS NEURAL TOPOLOGY</span>
            </div>
            <div className="topology-sub-label">
              <span>Live Mesh &bull; 8 Clusters &bull; 38 Specialists</span>
            </div>
          </div>
          <button 
            type="button" 
            className="topology-view-pill-btn"
            onClick={(e) => {
              e.stopPropagation();
              setViewMode(viewMode === 'topology' ? 'grid' : 'topology');
            }}
          >
            {viewMode === 'topology' ? '← Back to Grid' : 'Open Topology ↗'}
          </button>
        </div>
      </div>

      {/* Toolbar & Filters */}
      <div className="agent-network-header">
        <AgentSearch 
          searchQuery={searchQuery}
          onChangeSearch={onChangeSearch}
          count={filteredAgents.length}
          total={agents.length}
          viewMode={viewMode}
          onChangeViewMode={setViewMode}
        />

        {viewMode !== 'topology' && (
          <AgentFilters 
            selectedDept={selectedDept}
            onSelectDept={onSelectDept}
            agents={agents}
          />
        )}
      </div>

      {/* View Switch: Neural Topology Full Canvas vs Grid/List Cards */}
      {viewMode === 'topology' ? (
        <AgentGraph
          agents={agents}
          connectedAgent={connectedAgent}
          onConnect={onConnectAgent}
          onInspect={onInspectAgent}
        />
      ) : loading && agents.length === 0 ? (
        <EmptyState 
          icon="🤖"
          title="Synchronizing Agent Registry..."
          description="Connecting to backend runtime to retrieve registered declarative specialists."
        />
      ) : filteredAgents.length === 0 ? (
        <EmptyState 
          icon="🔍"
          title="No Specialists Match Your Criteria"
          description={`No agents found under department "${selectedDept}" matching "${searchQuery}".`}
        />
      ) : (
        <div className={viewMode === 'list' ? 'agent-cards-list-view' : 'agent-cards-grid'}>
          {byLevelDesc(filteredAgents).map(agent => {
            const isConnected = (connectedAgent || '').toLowerCase() === agentKey(agent);
            return (
              <AgentCard 
                key={agent.id || agentKey(agent)}
                agent={agent}
                isConnected={isConnected}
                onConnect={onConnectAgent}
                onInspect={onInspectAgent}
                viewMode={viewMode}
              />
            );
          })}
        </div>
      )}

      {/* Inspector Modal */}
      {inspectedAgent && (
        <AgentInspector 
          agent={inspectedAgent}
          onClose={onCloseInspect}
          onConnectAndSpeak={onConnectAgent}
        />
      )}
    </div>
  );
}
