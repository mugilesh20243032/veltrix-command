export const NAVIGATION_SECTIONS = [
  {
    title: 'COMMAND',
    items: [
      { id: 'command', label: 'Command Center', icon: 'Zap', path: '/command' }
    ]
  },
  {
    title: 'ORCHESTRATION',
    items: [
      { id: 'agents', label: 'Agent Network', icon: 'Bot', path: '/agents', showBadge: 'agents' },
      { id: 'tasks', label: 'Task Center', icon: 'ClipboardList', path: '/tasks', showBadge: 'tasks' }
    ]
  },
  {
    title: 'INTELLIGENCE',
    items: [
      { id: 'memory', label: 'Memory Vault', icon: 'Brain', path: '/memory' },
      { id: 'council', label: 'Council & Briefings', icon: 'Building2', path: '/council' }
    ]
  },
  {
    title: 'SYSTEM',
    items: [
      { id: 'telemetry', label: 'Hardware Telemetry', icon: 'BarChart3', path: '/telemetry' }
    ]
  }
];
