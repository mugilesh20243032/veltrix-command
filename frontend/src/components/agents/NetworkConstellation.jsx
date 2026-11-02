import React from 'react';

const NODES = [
  { id: 'maya', name: 'Maya', role: 'Orchestrator', x: 260, y: 35, primary: true },
  { id: 'byte', name: 'Byte', role: 'Hardware VRAM', x: 120, y: 75 },
  { id: 'dev', name: 'Devon', role: 'Engineering', x: 400, y: 75 },
  { id: 'aria', name: 'Aria', role: 'Research AI', x: 60, y: 25 },
  { id: 'warren', name: 'Warren', role: 'Economics', x: 460, y: 25 },
  { id: 'atlas', name: 'Atlas', role: 'Infrastructure', x: 200, y: 95 },
  { id: 'echo', name: 'Ethan', role: 'Speech Synthesis', x: 320, y: 95 }
];

const LINKS = [
  { from: 0, to: 1 },
  { from: 0, to: 2 },
  { from: 0, to: 5 },
  { from: 0, to: 6 },
  { from: 1, to: 3 },
  { from: 2, to: 4 },
  { from: 5, to: 6 }
];

export function NetworkConstellation({ onSelectAgent, connectedAgent = 'maya' }) {
  return (
    <div className="agent-constellation-container">
      <div className="constellation-header">
        <span className="constellation-title">AUTONOMOUS NEURAL TOPOLOGY</span>
        <span className="constellation-sub">Live Inter-Specialist Routing Mesh</span>
      </div>

      <div className="constellation-canvas-wrapper">
        <svg viewBox="0 0 520 120" className="constellation-svg">
          {/* Connecting Neural Links */}
          {LINKS.map((link, idx) => {
            const source = NODES[link.from];
            const target = NODES[link.to];
            return (
              <g key={idx}>
                <line
                  x1={source.x}
                  y1={source.y}
                  x2={target.x}
                  y2={target.y}
                  stroke="var(--border-subtle)"
                  strokeWidth="1.2"
                  strokeDasharray="3 3"
                  className="constellation-link"
                />
                {/* Animated traveling data particle */}
                <circle
                  r="2"
                  fill="var(--brand-primary)"
                  className={`constellation-particle particle-flow-${idx % 3}`}
                >
                  <animateMotion
                    path={`M ${source.x} ${source.y} L ${target.x} ${target.y}`}
                    dur={`${3 + (idx % 3) * 1.2}s`}
                    repeatCount="indefinite"
                  />
                </circle>
              </g>
            );
          })}

          {/* Neural Specialist Nodes */}
          {NODES.map((node) => {
            const isConnected = (connectedAgent || '').toLowerCase() === node.id;
            return (
              <g 
                key={node.id} 
                className={`constellation-node-group ${isConnected ? 'connected' : ''}`}
                onClick={() => onSelectAgent && onSelectAgent(node.id)}
                style={{ cursor: 'pointer' }}
              >
                {/* Subtle Pulse Ring */}
                <circle
                  cx={node.x}
                  cy={node.y}
                  r={node.primary ? 14 : 10}
                  fill={isConnected ? 'rgba(245, 158, 11, 0.25)' : 'rgba(245, 158, 11, 0.08)'}
                  stroke={isConnected ? 'var(--brand-primary)' : 'rgba(245, 158, 11, 0.4)'}
                  strokeWidth="1.2"
                  className="node-pulse-circle"
                />
                {/* Node Core */}
                <circle
                  cx={node.x}
                  cy={node.y}
                  r={node.primary ? 5 : 4}
                  fill={node.primary ? 'var(--brand-hover)' : 'var(--brand-primary)'}
                />
                {/* Node Label */}
                <text
                  x={node.x}
                  y={node.y - 12}
                  textAnchor="middle"
                  fill="var(--text-primary)"
                  fontSize="9.5"
                  fontWeight="600"
                  fontFamily="var(--font-sans)"
                  className="node-label-text"
                >
                  {node.name}
                </text>
                <text
                  x={node.x}
                  y={node.y + 16}
                  textAnchor="middle"
                  fill="var(--text-muted)"
                  fontSize="7.5"
                  fontFamily="var(--font-mono)"
                >
                  {node.role}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}
