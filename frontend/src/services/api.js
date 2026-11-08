const isPort3000 = typeof window !== 'undefined' && window.location.port === '3000';
export const API_BASE = isPort3000 ? 'http://localhost:8000' : '';

async function request(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint}`;
  const config = {
    headers: {
      'Content-Type': 'application/json',
      ...options.headers
    },
    ...options
  };

  const response = await fetch(url, config);
  if (!response.ok) {
    const errorText = await response.text().catch(() => '');
    throw new Error(`API Error ${response.status}: ${errorText || response.statusText}`);
  }
  return response.json();
}

export const api = {
  // Agent Registry
  getAgents: () => request('/api/agents'),

  // Autonomous Task Center
  getTasks: () => request('/api/tasks'),
  createTask: (title, assigned_to = 'maya') => request('/api/tasks', {
    method: 'POST',
    body: JSON.stringify({ title, assigned_to })
  }),
  deleteTask: (taskId) => request(`/api/tasks/${taskId}`, { method: 'DELETE' }),
  clearTasks: () => request('/api/tasks', { method: 'DELETE' }),

  // Council & Briefings
  getMeetings: () => request('/api/council/meetings'),
  getReports: () => request('/api/reports/daily'),

  // Real runtime / memory state (no hardcoded claims in the UI)
  getRuntime: () => request('/api/insights/runtime'),
  getMemoryStats: () => request('/api/insights/memory'),

  // Telemetry & Health
  getTelemetry: () => request('/api/system/telemetry'),
  getHealth: () => request('/api/system/health'),

  // Memory Vault & Qdrant Semantic Search
  searchKnowledge: (query = '') => request(`/api/knowledge?q=${encodeURIComponent(query)}`),

  // Agentic Workflow Orchestration
  converse: (message, session_id, connected_agent, raw_transcript) => request('/api/conversations', {
    method: 'POST',
    body: JSON.stringify({ message, session_id, connected_agent, raw_transcript })
  }),

  setConnectedAgent: (session_id, connected_agent) => request('/api/conversations/agent', {
    method: 'POST',
    body: JSON.stringify({ session_id, connected_agent })
  }),

  // Session Isolation & Lifecycle
  resetSession: (session_id) => request('/api/conversations/reset', {
    method: 'POST',
    body: JSON.stringify({ session_id })
  }),

  // Human-Confirmed Specialist Handoff
  getPendingHandoff: (session_id) => request(`/api/conversations/handoff/pending?session_id=${encodeURIComponent(session_id)}`),
  acceptHandoff: (session_id, target_agent, handoff_id) => request('/api/conversations/handoff/accept', {
    method: 'POST',
    body: JSON.stringify({ session_id, target_agent, handoff_id })
  }),

  // Local Neural Voice Synthesis (Chatterbox / TTS)
  synthesizeSpeech: (text, agent_key) => request('/api/voice/synthesize', {
    method: 'POST',
    body: JSON.stringify({ text, agent_key })
  })
};
