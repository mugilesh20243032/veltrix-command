/**
 * The latest catalog from /api/catalog, for code that is not a React component (e.g. browser-voice selection).
 * Components should use useCatalog() from context/CatalogContext instead.
 */
let current = null;

export const setCatalog = (catalog) => { current = catalog; };
export const getCatalog = () => current;

/** Neutral default used only when the catalog is unavailable; it carries no per-agent data. */
export const DEFAULT_BROWSER_VOICE = { gender: 'female', voiceKeywords: ['female'], pitch: 1, rate: 1 };

/**
 * The agent's name as people say it ("echo" -> "Ethan", "dev" -> "Devon"). Routing keys are not names: spoken in
 * capitals ("Connected to DEV") text-to-speech spells them letter by letter, and some are other words ("echo", "open").
 */
export function displayNameFor(agentKey) {
  const key = String(agentKey || '').toLowerCase();
  const agent = current && current.agents && current.agents.find((a) => a.key === key);
  if (agent && agent.name) return agent.name;
  return key ? key.charAt(0).toUpperCase() + key.slice(1) : 'Maya';
}

export function browserVoiceFor(agentKey) {
  const key = String(agentKey || '').toLowerCase();
  const agent = current && current.agents.find((a) => a.key === key);
  return (agent && agent.presentation && agent.presentation.browser_voice) || DEFAULT_BROWSER_VOICE;
}
