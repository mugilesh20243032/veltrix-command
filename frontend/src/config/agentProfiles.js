/**
 * Visual persona of every agent, used to draw its procedural portrait (see AgentAvatar).
 * Keyed by agent_key. Genders match the Kokoro voice roster in backend/app/voice/voice_roster.py.
 *
 *  skin   0-5 human tones, 6 = machine plating
 *  hair   short | long | bob | mohawk | buzz | bun | spiky | slick | afro | ponytail | hood | none
 *  facial none | stubble | beard | goatee | longbeard
 *  brow   flat | angled | raised
 *  acc    visor glasses headset earpiece mask antenna halo cap monocle cyberEye tie scarf cheekLines plates gogglesUp
 */
export const SKIN_TONES = ['#f3d2b3', '#e2b08a', '#c68a62', '#9a6a46', '#6e4a32', '#4a3123', '#aab6c4'];

const P = (gender, skin, hair, hairColor, facial, eye, jacket, brow, acc = []) =>
  ({ gender, skin, hair, hairColor, facial, eye, jacket, brow, acc });

export const AGENT_PROFILES = {
  // Central operations
  maya:       P('f', 1, 'long',     '#2a1b4a', 'none',    '#fcee09', '#14141f', 'raised', ['halo']),
  atlas:      P('m', 4, 'buzz',     '#0c0c12', 'stubble', '#00f0ff', '#0f2a30', 'flat',   ['earpiece']),
  phoenix:    P('m', 2, 'spiky',    '#ff6a1f', 'none',    '#ff8a1f', '#2a1208', 'angled', ['cheekLines']),
  // Engineering
  architect:  P('m', 0, 'slick',    '#8a8f9c', 'none',    '#00f0ff', '#1b1e2b', 'flat',   ['glasses', 'tie']),
  arjun:      P('m', 3, 'short',    '#0c0c12', 'beard',   '#fcee09', '#1a1f33', 'flat',   ['headset']),
  dev:        P('m', 1, 'short',    '#5a3a22', 'stubble', '#00ff9c', '#142a1f', 'raised', ['cap']),
  shield:     P('m', 4, 'none',     '#000000', 'none',    '#ff2a4d', '#1c0f14', 'angled', ['mask']),
  tara:       P('f', 2, 'bob',      '#ff2d95', 'none',    '#ff2d95', '#1d1230', 'raised', ['glasses']),
  testy:      P('f', 0, 'short',    '#00f0ff', 'none',    '#fcee09', '#101a2a', 'angled', ['monocle']),
  // AI / technology
  aria:       P('f', 1, 'long',     '#00c8e0', 'none',    '#00f0ff', '#101a2a', 'raised', ['visor']),
  byte:       P('m', 0, 'mohawk',   '#00ff9c', 'none',    '#00ff9c', '#0f2a1f', 'raised', ['visor']),
  forge:      P('m', 2, 'short',    '#3a2a1c', 'stubble', '#ff8a1f', '#2a1a0a', 'flat',   ['gogglesUp']),
  open:       P('m', 3, 'afro',     '#16120e', 'goatee',  '#fcee09', '#1d1d2a', 'raised', ['earpiece']),
  pixel:      P('f', 1, 'spiky',    '#b26bff', 'none',    '#ff2d95', '#1d1230', 'raised', ['cyberEye']),
  robo:       P('m', 6, 'none',     '#000000', 'none',    '#ff2a4d', '#16171f', 'flat',   ['plates', 'antenna']),
  sonic:      P('m', 4, 'short',    '#0c0c12', 'none',    '#4d7cff', '#12183a', 'raised', ['headset']),
  // Business / economics
  finley:     P('m', 0, 'slick',    '#4a3a2a', 'none',    '#00f0ff', '#161c2a', 'flat',   ['tie']),
  ledger:     P('m', 2, 'short',    '#9aa0ad', 'none',    '#00f0ff', '#1a1f2e', 'flat',   ['glasses', 'tie']),
  scout:      P('f', 3, 'ponytail', '#1a1208', 'none',    '#fcee09', '#2a2308', 'raised', ['earpiece']),
  warren:     P('m', 1, 'slick',    '#c8ccd6', 'stubble', '#00f0ff', '#12161f', 'flat',   ['tie']),
  // Creative
  lens:       P('f', 2, 'bob',      '#0c0c12', 'none',    '#00ff9c', '#0f2a22', 'raised', ['monocle']),
  muse:       P('f', 1, 'long',     '#ff7ac8', 'none',    '#00ff9c', '#241030', 'raised', ['cheekLines']),
  story:      P('f', 2, 'long',     '#5a3320', 'none',    '#ffb347', '#2a1a10', 'raised', ['scarf']),
  writer:     P('m', 0, 'short',    '#3a2a1c', 'none',    '#00ff9c', '#1f2a22', 'flat',   ['glasses', 'scarf']),
  // World intelligence
  echo:       P('m', 0, 'short',    '#d8b24a', 'none',    '#1fe0c0', '#102a28', 'raised', ['earpiece']),
  luna:       P('f', 0, 'bun',      '#b9c2d6', 'none',    '#b26bff', '#1a1430', 'raised', ['visor']),
  nova:       P('f', 3, 'bob',      '#1fe0c0', 'none',    '#1fe0c0', '#0f2a28', 'raised', ['earpiece']),
  orbit:      P('m', 1, 'short',    '#2a2a44', 'none',    '#4d7cff', '#12183a', 'raised', ['visor', 'antenna']),
  pulse:      P('f', 4, 'spiky',    '#1fe0c0', 'none',    '#00f0ff', '#0f2a28', 'angled', ['earpiece', 'cheekLines']),
  sentinel:   P('m', 2, 'buzz',     '#1a1a22', 'beard',   '#9ba6cf', '#1a1d28', 'flat',   ['earpiece']),
  // Knowledge
  library:    P('f', 1, 'bun',      '#6a4a2a', 'none',    '#4d7cff', '#1a2040', 'flat',   ['glasses', 'scarf']),
  mentor:     P('m', 3, 'short',    '#8a8f9c', 'beard',   '#4d7cff', '#1f2438', 'flat',   ['scarf']),
  sage:       P('m', 0, 'long',     '#e6e9f2', 'longbeard', '#4d7cff', '#1a1f38', 'flat', []),
  scholar:    P('f', 2, 'bob',      '#2a1b14', 'none',    '#4d7cff', '#1a2040', 'flat',   ['glasses']),
  // Meta intelligence
  connector:  P('m', 3, 'short',    '#0c0c12', 'none',    '#b26bff', '#221438', 'raised', ['antenna']),
  historian:  P('f', 0, 'bun',      '#a9afbf', 'none',    '#b26bff', '#221438', 'flat',   ['monocle']),
  skeptic:    P('m', 1, 'hood',     '#1d1330', 'stubble', '#b26bff', '#1d1330', 'angled', ['glasses']),
  strategist: P('m', 2, 'slick',    '#2a1b14', 'none',    '#b26bff', '#1a1030', 'angled', ['cyberEye', 'tie']),
};

const FALLBACK = P('f', 1, 'short', '#2a1b4a', 'none', '#00f0ff', '#14141f', 'flat', []);
export const profileFor = (key) => AGENT_PROFILES[String(key || '').toLowerCase()] || FALLBACK;
