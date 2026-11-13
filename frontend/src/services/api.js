import { API_BASE, UNAUTHORIZED_EVENT, clearToken, getToken } from './config';

export { API_BASE };

async function request(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint}`;
  const { headers: extraHeaders, ...rest } = options;
  const headers = { 'Content-Type': 'application/json', ...extraHeaders };
  const token = getToken();
  if (token && !headers.Authorization) headers.Authorization = `Bearer ${token}`;

  const response = await fetch(url, { ...rest, headers });
  if (response.status === 401) {
    clearToken();
    if (typeof window !== 'undefined') window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  }
  if (!response.ok) {
    const errorText = await response.text().catch(() => '');
    throw new Error(`API Error ${response.status}: ${errorText || response.statusText}`);
  }
  return response.json();
}

export const api = {
  // Accounts
  register: (email, password, display_name = '') => request('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify({ email, password, display_name })
  }),
  login: (email, password) => request('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password })
  }),
  me: () => request('/api/auth/me'),
  getAuthMode: () => request('/api/auth/mode'),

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
  converse: (message, session_id, connected_agent, raw_transcript, run_id, approved_tools) => request('/api/conversations', {
    method: 'POST',
    body: JSON.stringify({ message, session_id, connected_agent, raw_transcript, run_id, approved_tools })
  }),

  // Catalog (agents, departments, tools) and run history
  getCatalog: () => request('/api/catalog'),
  listRuns: (limit = 20) => request(`/api/runs?limit=${limit}`),
  getRunEvents: (run_id, after = 0) => request(`/api/runs/${encodeURIComponent(run_id)}/events?after=${after}`),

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
