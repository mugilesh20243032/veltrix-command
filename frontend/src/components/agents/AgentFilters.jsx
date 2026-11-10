import React from 'react';
import { useCatalog } from '../../context/CatalogContext';

/** Tooltip for a department pill: what was actually verified, or honestly why not. */
export function verificationTitle(dept, v) {
  if (dept === 'ALL' || !v) return undefined;
  if (v.verified) return `Verified: ${v.passed} of ${v.passed + v.failed} tasks passed (${Math.round(v.success_rate * 100)}%) with ${v.model}`;
  if (v.state === 'stale') return 'Not verified: agents, tools or the model changed since the last check';
  if (v.state === 'failed') return `Not verified: ${v.detail}`;
  return 'Not verified yet';
}

export function AgentFilters({
  selectedDept = 'ALL', 
  onSelectDept,
  agents = [] 
}) {
  const { departments } = useCatalog();
  // Departments come from the catalog; before it loads, fall back to whatever the agents list itself contains.
  const names = departments.length ? departments.map((d) => d.name) : [...new Set(agents.map((a) => a.department).filter(Boolean))];
  const getCount = (dept) => {
    if (dept === 'ALL') return agents.length;
    return agents.filter(a => (a.department || '').toLowerCase() === dept.toLowerCase()).length;
  };

  return (
    <div className="department-filter-pills">
      {['ALL', ...names].map(dept => {
        const count = getCount(dept);
        const label = dept === 'ALL' ? 'All' : dept;
        const verification = departments.find((d) => d.name === dept)?.verification;
        const verified = Boolean(verification?.verified);

        return (
          <button
            key={dept}
            className={`dept-pill ${selectedDept === dept ? 'active' : ''}`}
            onClick={() => onSelectDept(dept)}
            title={verificationTitle(dept, verification)}
          >
            <span>{label}</span>
            {verified && <span className="dept-verified" aria-label="verified" data-testid={`verified-${dept}`}>✓</span>}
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
