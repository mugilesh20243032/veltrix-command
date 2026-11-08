/**
 * The identifier the backend routes on ("luna", "maya", …).
 * /api/agents returns each agent's database UUID in `id` and its routing key in `agent_key`;
 * connecting, task assignment and session state must all use the key, never the UUID.
 */
export const agentKey = (agent) =>
  String(agent?.agent_key || agent?.key || agent?.id || agent?.name || '').toLowerCase();
