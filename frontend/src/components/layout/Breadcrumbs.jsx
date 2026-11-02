import React from 'react';

const ROUTE_NAMES = {
  command: 'Command Center',
  agents: 'Agent Network',
  telemetry: 'Hardware Telemetry',
  tasks: 'Task Center',
  memory: 'Memory Vault',
  council: 'Council & Briefings'
};

export function Breadcrumbs({ activeTab }) {
  return (
    <div className="view-breadcrumb">
      <span className="breadcrumb-root">VELTRIX</span>
      <span className="breadcrumb-separator">/</span>
      <span className="breadcrumb-current">{ROUTE_NAMES[activeTab] || 'Command Center'}</span>
    </div>
  );
}
