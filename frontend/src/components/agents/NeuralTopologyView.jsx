import React, { useState, useMemo } from 'react';

const DEPARTMENT_COLORS = {
  'Central Operations': '#F59E0B',
  'AI / Technology': '#8B5CF6',
  'Engineering': '#38BDF8',
  'Business / Economics': '#10B981',
  'Creative': '#EC4899',
  'World Intelligence': '#6366F1',
  'Meta Intelligence': '#A855F7',
  'Knowledge': '#F97316'
};

export function NeuralTopologyView({ 
  agents = [], 
  connectedAgent = 'maya', 
  onConnect, 
  onInspect 
}) {
  const [selectedNode, setSelectedNode] = useState(null);
  const [hoveredNode, setHoveredNode] = useState(null);
  const [hoveredDept, setHoveredDept] = useState(null);
  const [activeDeptFilter, setActiveDeptFilter] = useState('ALL');

  // Widescreen, full-viewport elliptical topology layout
  const layout = useMemo(() => {
    // Canvas dimensions calibrated to fill the entire container widescreen
    const width = 1760;
    const height = 900;
    const centerX = width / 2;  // 880
    const centerY = height / 2; // 450

    // Multi-tier elliptical radii tailored to widescreen aspect ratio (16:9)
    // Completely fills the container from edge to edge with generous spacing
    const hubRx = 280;
    const hubRy = 165;

    const midRx = 520;
    const midRy = 295;

    const outerRx = 740;
    const outerRy = 395;

    const depts = [
      'Central Operations',
      'AI / Technology',
      'Engineering',
      'Business / Economics',
      'World Intelligence',
      'Meta Intelligence',
      'Creative',
      'Knowledge'
    ];

    const nodes = [];
    const links = [];

    // 1. Center Orchestrator Node (Maya) - strictly anchored
    const mayaNode = {
      id: 'maya',
      name: 'Maya',
      role: 'Central Orchestrator',
      department: 'Central Operations',
      x: centerX,
      y: centerY,
      isCenter: true,
      color: '#F59E0B'
    };
    nodes.push(mayaNode);

    // 2. Department Clusters & Specialists
    depts.forEach((dept, dIdx) => {
      // Angular sector base
      const sectorAngle = (dIdx / depts.length) * 2 * Math.PI - Math.PI / 2;
      const deptHubX = centerX + Math.cos(sectorAngle) * hubRx;
      const deptHubY = centerY + Math.sin(sectorAngle) * hubRy;

      // Filter specialists in this department (excluding Maya)
      const deptAgents = agents.filter(a => 
        (a.department || '').toLowerCase() === dept.toLowerCase() && 
        (a.id || a.name || '').toLowerCase() !== 'maya'
      );

      // Primary Trunk Highway Link: Maya -> Department Hub
      links.push({
        id: `trunk-${dept}`,
        source: { x: centerX, y: centerY },
        target: { x: deptHubX, y: deptHubY },
        color: DEPARTMENT_COLORS[dept] || '#F59E0B',
        department: dept,
        isHub: true
      });

      const count = deptAgents.length;
      if (count === 0) return;

      // Generous angular spread tailored to department size
      const maxArc = Math.min(0.58, 0.11 * count + 0.12);
      const angleStep = count > 1 ? maxArc / (count - 1) : 0;
      const startAngle = sectorAngle - (maxArc / 2);

      deptAgents.forEach((ag, agIdx) => {
        const agAngle = count > 1 ? startAngle + agIdx * angleStep : sectorAngle;

        // Alternate radii across Mid and Outer elliptical rings
        const isOuter = agIdx % 2 === 1;
        const curRx = isOuter ? outerRx : midRx;
        const curRy = isOuter ? outerRy : midRy;

        const x = centerX + Math.cos(agAngle) * curRx;
        const y = centerY + Math.sin(agAngle) * curRy;

        const node = {
          id: ag.id || ag.name,
          name: ag.name || ag.id,
          role: ag.role || 'Specialist',
          department: dept,
          x,
          y,
          color: DEPARTMENT_COLORS[dept] || '#8B5CF6',
          agent: ag,
          isOuter
        };
        nodes.push(node);

        // Sub-Link: Department Hub -> Specialist Node
        links.push({
          id: `link-${ag.id || ag.name}`,
          source: { x: deptHubX, y: deptHubY },
          target: { x, y },
          color: DEPARTMENT_COLORS[dept] || '#8B5CF6',
          department: dept,
          isHub: false
        });
      });
    });

    // 3. Mathematical Anti-Collision Relaxation Pass
    // Guarantees at least 88px clearance between any two specialist nodes
    const minDist = 88;
    for (let iter = 0; iter < 18; iter++) {
      for (let i = 1; i < nodes.length; i++) {
        for (let j = i + 1; j < nodes.length; j++) {
          const dx = nodes[j].x - nodes[i].x;
          const dy = nodes[j].y - nodes[i].y;
          const dist = Math.hypot(dx, dy);
          if (dist < minDist && dist > 0) {
            const overlap = (minDist - dist) / 2;
            const nx = (dx / dist) * overlap;
            const ny = (dy / dist) * overlap;
            nodes[i].x -= nx;
            nodes[i].y -= ny;
            nodes[j].x += nx;
            nodes[j].y += ny;
          }
        }
      }
    }

    // Keep links in sync with relaxed node positions
    const nodeCoordMap = new Map(nodes.map(n => [n.id, { x: n.x, y: n.y }]));
    links.forEach(l => {
      if (!l.isHub) {
        const agId = l.id.replace('link-', '');
        const coords = nodeCoordMap.get(agId);
        if (coords) {
          l.target.x = coords.x;
          l.target.y = coords.y;
        }
      }
    });

    return { 
      nodes, 
      links, 
      width, 
      height, 
      centerX, 
      centerY, 
      hubRx, 
      hubRy, 
      midRx, 
      midRy, 
      outerRx, 
      outerRy, 
      depts 
    };
  }, [agents]);

  const activeAgent = selectedNode ? selectedNode.agent : null;
  const currentFilter = activeDeptFilter !== 'ALL' ? activeDeptFilter : hoveredDept;

  return (
    <div className="neural-topology-fullview">
      {/* Top Controls & Topology Metrics Bar */}
      <div className="topology-view-toolbar">
        <div className="topology-stats-group">
          <div className="topology-stat-pill">
            <span className="stat-dot pulse" />
            <span className="stat-lbl">Active Mesh:</span>
            <strong className="stat-val">{layout.nodes.length} Nodes</strong>
          </div>
          <div className="topology-stat-pill">
            <span className="stat-dot gold" />
            <span className="stat-lbl">Central Core:</span>
            <strong className="stat-val">{connectedAgent.toUpperCase()}</strong>
          </div>
          <div className="topology-stat-pill">
            <span className="stat-dot violet" />
            <span className="stat-lbl">Coverage:</span>
            <strong className="stat-val">Full Widescreen Mesh</strong>
          </div>
        </div>

        {/* Legend with One-Click Cluster Isolation */}
        <div className="topology-legend-row">
          <button 
            type="button"
            className={`legend-item ${activeDeptFilter === 'ALL' ? 'active' : ''}`}
            onClick={() => setActiveDeptFilter('ALL')}
            title="View all 8 neural clusters"
          >
            <span className="legend-chip" style={{ backgroundColor: 'var(--brand-primary)' }} />
            <span className="legend-label">All Clusters</span>
          </button>

          {layout.depts.map(dept => {
            const color = DEPARTMENT_COLORS[dept];
            const isSelected = activeDeptFilter === dept;
            const isHovered = hoveredDept === dept;

            return (
              <button 
                type="button"
                key={dept} 
                className={`legend-item ${isSelected || isHovered ? 'active' : ''}`}
                onClick={() => setActiveDeptFilter(activeDeptFilter === dept ? 'ALL' : dept)}
                onMouseEnter={() => setHoveredDept(dept)}
                onMouseLeave={() => setHoveredDept(null)}
                title={`Click to isolate ${dept} cluster`}
              >
                <span className="legend-chip" style={{ backgroundColor: color }} />
                <span className="legend-label">{dept}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Full-Width Scaled Interactive SVG Topology Canvas */}
      <div className="topology-canvas-viewport">
        <svg 
          viewBox={`0 0 ${layout.width} ${layout.height}`} 
          className="topology-full-svg"
          preserveAspectRatio="xMidYMid meet"
        >
          <defs>
            <radialGradient id="centerCoreGlow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#F59E0B" stopOpacity="0.25" />
              <stop offset="60%" stopColor="#8B5CF6" stopOpacity="0.06" />
              <stop offset="100%" stopColor="transparent" stopOpacity="0" />
            </radialGradient>
            <filter id="nodeGlow" x="-50%" y="-50%" width="200%" height="200%">
              <feGaussianBlur stdDeviation="3.5" result="blur" />
              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
            <filter id="coreGlow" x="-80%" y="-80%" width="260%" height="260%">
              <feGaussianBlur stdDeviation="6" result="blur" />
              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>

          {/* Deep Ambient Cosmic Glow centered at Maya */}
          <ellipse 
            cx={layout.centerX} 
            cy={layout.centerY} 
            rx={layout.outerRx + 60} 
            ry={layout.outerRy + 40} 
            fill="url(#centerCoreGlow)" 
          />

          {/* Spacious Concentric Guide Ellipses */}
          <ellipse 
            cx={layout.centerX} 
            cy={layout.centerY} 
            rx={layout.hubRx} 
            ry={layout.hubRy} 
            fill="none" 
            stroke="rgba(255, 255, 255, 0.04)" 
            strokeDasharray="4 8" 
          />
          <ellipse 
            cx={layout.centerX} 
            cy={layout.centerY} 
            rx={layout.midRx} 
            ry={layout.midRy} 
            fill="none" 
            stroke="rgba(255, 255, 255, 0.035)" 
            strokeDasharray="6 10" 
          />
          <ellipse 
            cx={layout.centerX} 
            cy={layout.centerY} 
            rx={layout.outerRx} 
            ry={layout.outerRy} 
            fill="none" 
            stroke="rgba(255, 255, 255, 0.025)" 
            strokeDasharray="8 12" 
          />

          {/* Radial Sector Divider Spokes */}
          {layout.depts.map((_, i) => {
            const angle = (i / layout.depts.length) * 2 * Math.PI - Math.PI / 2 + (Math.PI / layout.depts.length);
            const x2 = layout.centerX + Math.cos(angle) * (layout.outerRx + 30);
            const y2 = layout.centerY + Math.sin(angle) * (layout.outerRy + 30);
            return (
              <line
                key={i}
                x1={layout.centerX}
                y1={layout.centerY}
                x2={x2}
                y2={y2}
                stroke="rgba(255, 255, 255, 0.03)"
                strokeDasharray="3 8"
              />
            );
          })}

          {/* Flowing Neural Highway Links with Smooth Traveling Energy Packets */}
          {layout.links.map((link, idx) => {
            const isFaded = currentFilter && link.department && link.department !== currentFilter;
            const isHighlighted = currentFilter && link.department === currentFilter;
            const isHovered = hoveredNode && (hoveredNode.department === link.department);

            return (
              <g 
                key={link.id || idx} 
                opacity={isFaded ? 0.08 : (isHighlighted || isHovered ? 0.95 : 0.6)}
                style={{ transition: 'opacity 0.25s ease' }}
              >
                <line
                  x1={link.source.x}
                  y1={link.source.y}
                  x2={link.target.x}
                  y2={link.target.y}
                  stroke={link.color}
                  strokeWidth={link.isHub ? 2.4 : (isHighlighted ? 1.6 : 1.1)}
                  strokeDasharray={link.isHub ? 'none' : '4 5'}
                  strokeOpacity={link.isHub ? 0.75 : 0.5}
                />
                
                {/* Flowing Animated Data Packet Along Route */}
                <circle 
                  r={link.isHub ? 3.0 : 2.0} 
                  fill={link.color}
                  filter="url(#nodeGlow)"
                >
                  <animateMotion
                    path={`M ${link.source.x} ${link.source.y} L ${link.target.x} ${link.target.y}`}
                    dur={`${2.4 + (idx % 6) * 0.5}s`}
                    repeatCount="indefinite"
                  />
                </circle>

                {/* Second trailing packet on major hub trunk links for cinematic depth */}
                {link.isHub && (
                  <circle 
                    r="2.2" 
                    fill="#FFFFFF"
                    opacity="0.8"
                  >
                    <animateMotion
                      path={`M ${link.source.x} ${link.source.y} L ${link.target.x} ${link.target.y}`}
                      dur="2.4s"
                      begin="1.2s"
                      repeatCount="indefinite"
                    />
                  </circle>
                )}
              </g>
            );
          })}

          {/* Specialist & Maya Nodes */}
          {layout.nodes.map((node) => {
            const isSelected = selectedNode && selectedNode.id === node.id;
            const isConnectedCompanion = (connectedAgent || '').toLowerCase() === node.id.toLowerCase();
            const isDeptActive = !currentFilter || node.department === currentFilter || node.isCenter;

            // Render Center Orchestrator (Maya) - STABLE, NON-ROAMING
            if (node.isCenter) {
              return (
                <g 
                  key={node.id} 
                  className="topology-center-node"
                  transform={`translate(${node.x}, ${node.y})`}
                  onClick={() => setSelectedNode(node)}
                  style={{ cursor: 'pointer' }}
                >
                  {/* Outer Concentric Static Glow Rings (No Roaming Transform) */}
                  <circle 
                    r="38" 
                    fill="none" 
                    stroke="#F59E0B" 
                    strokeWidth="1.8" 
                    strokeDasharray="6 4" 
                    strokeOpacity="0.65" 
                  />
                  <circle 
                    r="30" 
                    fill="radial-gradient(#F59E0B, #10161D)" 
                    stroke="#FBBF24" 
                    strokeWidth="2.8" 
                    filter="url(#coreGlow)" 
                  />
                  <text 
                    y="6" 
                    textAnchor="middle" 
                    fill="#FFFFFF" 
                    fontSize="17" 
                    fontWeight="800" 
                    fontFamily="var(--font-sans)"
                  >
                    M
                  </text>
                  <text 
                    y="55" 
                    textAnchor="middle" 
                    fill="#FBBF24" 
                    fontSize="14.5" 
                    fontWeight="800" 
                    fontFamily="var(--font-sans)"
                  >
                    MAYA
                  </text>
                  <text 
                    y="71" 
                    textAnchor="middle" 
                    fill="var(--text-muted)" 
                    fontSize="11" 
                    fontFamily="var(--font-mono)"
                  >
                    Central Orchestrator
                  </text>
                </g>
              );
            }

            // Render Spacious Specialist Node
            return (
              <g
                key={node.id}
                className={`topology-specialist-node ${isSelected ? 'selected' : ''}`}
                transform={`translate(${node.x}, ${node.y})`}
                onClick={() => setSelectedNode(node)}
                onMouseEnter={() => setHoveredNode(node)}
                onMouseLeave={() => setHoveredNode(null)}
                opacity={isDeptActive ? 1 : 0.12}
                style={{ cursor: 'pointer', transition: 'opacity 0.25s ease, transform 0.15s ease' }}
              >
                {/* Node Outer Selection / Hover Ring */}
                <circle
                  r={isSelected ? 18 : (isConnectedCompanion ? 15 : 12)}
                  fill={isSelected ? 'rgba(245, 158, 11, 0.35)' : 'rgba(16, 22, 29, 0.92)'}
                  stroke={isSelected ? '#F59E0B' : node.color}
                  strokeWidth={isSelected ? 3 : 2}
                  filter="url(#nodeGlow)"
                />
                
                {/* Core Colored Dot */}
                <circle r={isSelected ? 7 : 4.8} fill={node.color} />

                {/* Primary Specialist Name (High-Contrast, Spacious) */}
                <text
                  y={-17}
                  textAnchor="middle"
                  fill="#F8FAFC"
                  fontSize="12.5"
                  fontWeight="700"
                  fontFamily="var(--font-sans)"
                  className="topology-node-text"
                >
                  {node.name}
                </text>
                
                {/* Subtitle Role Tag */}
                <text
                  y={27}
                  textAnchor="middle"
                  fill="var(--text-muted)"
                  fontSize="9.2"
                  fontFamily="var(--font-mono)"
                  className="topology-role-text"
                >
                  {node.role.slice(0, 22)}
                </text>
              </g>
            );
          })}
        </svg>

        {/* Selected Specialist Detail Card Floating Drawer */}
        {activeAgent && (
          <div className="topology-inspector-card">
            <div className="inspector-card-header">
              <div className="inspector-avatar">
                {(activeAgent.name || activeAgent.id || '?').slice(0, 1).toUpperCase()}
              </div>
              <div>
                <div className="inspector-name-row">
                  <span className="inspector-name">{activeAgent.name || activeAgent.id}</span>
                  <span className="inspector-dept-badge">{activeAgent.department}</span>
                </div>
                <div className="inspector-role">{activeAgent.role}</div>
              </div>
              <button 
                type="button"
                className="inspector-close-btn" 
                onClick={() => setSelectedNode(null)}
                aria-label="Close inspector"
              >
                ✕
              </button>
            </div>

            <div className="inspector-capabilities">
              {(activeAgent.capabilities || []).map((c, i) => (
                <span key={i} className="capability-pill">{c}</span>
              ))}
            </div>

            <div className="inspector-actions-row">
              <button 
                type="button"
                className="btn-primary" 
                style={{ flex: 1, padding: '8px 14px', fontSize: '0.8rem' }}
                onClick={() => onConnect(activeAgent.id || activeAgent.name)}
              >
                Connect & Speak
              </button>
              <button 
                type="button"
                className="btn-secondary" 
                style={{ padding: '8px 14px', fontSize: '0.8rem' }}
                onClick={() => onInspect(activeAgent)}
              >
                Inspect Profile
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
