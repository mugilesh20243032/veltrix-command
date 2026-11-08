/**
 * How an agent's portrait is drawn. The per-agent values live in each agent's YAML file under
 * presentation.avatar and arrive through /api/catalog; this file only holds the renderer's constants.
 *
 *  skin   0-5 human tones, 6 = machine plating
 *  hair   short | long | bob | mohawk | buzz | bun | spiky | slick | afro | ponytail | hood | none
 *  facial none | stubble | beard | goatee | longbeard
 *  brow   flat | angled | raised
 *  acc    visor glasses headset earpiece mask antenna halo cap monocle cyberEye tie scarf cheekLines plates gogglesUp
 */
export const SKIN_TONES = ['#f3d2b3', '#e2b08a', '#c68a62', '#9a6a46', '#6e4a32', '#4a3123', '#aab6c4'];

/** Shown only until the catalog loads, or for an agent that has no portrait defined. */
export const FALLBACK_PROFILE = {
  gender: 'f', skin: 1, hair: 'short', hairColor: '#2a1b4a', facial: 'none', eye: '#00f0ff',
  jacket: '#14141f', brow: 'flat', acc: [],
};

/** Fill any missing field from the fallback so a partial YAML entry can never break the renderer. */
export function normalizeProfile(raw) {
  if (!raw || typeof raw !== 'object') return FALLBACK_PROFILE;
  const skin = Number.isInteger(raw.skin) && raw.skin >= 0 && raw.skin < SKIN_TONES.length ? raw.skin : FALLBACK_PROFILE.skin;
  return { ...FALLBACK_PROFILE, ...raw, skin, acc: Array.isArray(raw.acc) ? raw.acc : [] };
}
