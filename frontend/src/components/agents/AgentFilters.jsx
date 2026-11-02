import React from 'react';
import { AGENT_DEPARTMENTS } from '../../config/ui';

export function AgentFilters({ 
  selectedDept = 'ALL', 
  onSelectDept,
  agents = [] 
}) {
  const getCount = (dept) => {
    if (dept === 'ALL') return agents.length;
    return agents.filter(a => (a.department || '').toLowerCase() === dept.toLowerCase()).length;
  };

  return (
    <div className="department-filter-pills">
      {AGENT_DEPARTMENTS.map(dept => {
        const count = getCount(dept);
        const label = dept === 'ALL' ? 'All' : dept;

        return (
          <button
            key={dept}
            className={`dept-pill ${selectedDept === dept ? 'active' : ''}`}
            onClick={() => onSelectDept(dept)}
          >
            <span>{label}</span>
            <span className="dept-count-badge">{count}</span>
          </button>
        );
      })}
    </div>
  );
}

export function AgentSearch({ 
  searchQuery, 
  onChangeSearch, 
  count = 0, 
  total = 0,
  viewMode = 'grid',
  onChangeViewMode
}) {
  return (
    <div className="agent-network-toolbar">
      <div className="search-input-wrapper">
        <span className="search-icon-inside">🔍</span>
        <input 
          type="text" 
          className="search-input"
          placeholder="Search agents by name, role, capability, tool..."
          value={searchQuery}
          onChange={e => onChangeSearch(e.target.value)}
        />
      </div>

      <div className="toolbar-controls-right">
        <div className="showing-agents-count">
          Showing <strong>{count}</strong> of <strong>{total}</strong> specialists
        </div>

        {onChangeViewMode && (
          <div className="view-mode-toggle-group">
            <button 
              className={`view-toggle-btn ${viewMode === 'grid' ? 'active' : ''}`}
              onClick={() => onChangeViewMode('grid')}
              title="Grid View"
            >
              田 Grid
            </button>
            <button 
              className={`view-toggle-btn ${viewMode === 'list' ? 'active' : ''}`}
              onClick={() => onChangeViewMode('list')}
              title="List View"
            >
              ☰ List
            </button>
            <button 
              className={`view-toggle-btn ${viewMode === 'topology' ? 'active' : ''}`}
              onClick={() => onChangeViewMode('topology')}
              title="Autonomous Neural Topology Map"
            >
              🕸️ Topology
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
