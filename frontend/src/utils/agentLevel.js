/** The agent's level (1-4): its declared tier, or one derived from how many capabilities it has. */
export function agentLevel(agent) {
  if (agent && agent.tier) return Number(agent.tier);
  const capCount = ((agent && agent.capabilities) || []).length;
  return Math.min(4, Math.max(1, Math.floor((capCount + 2) / 1.5)));
}

/** Highest level first; within a level, by name. Returns a new array. */
export function byLevelDesc(agents) {
  return [...agents].sort((a, b) => agentLevel(b) - agentLevel(a)
    || String(a.name || '').localeCompare(String(b.name || '')));
}
