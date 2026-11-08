import React, { useId, memo } from 'react';
import { SKIN_TONES } from '../../config/agentProfiles';
import { useCatalog } from '../../context/CatalogContext';
import { agentKey as keyOf } from '../../utils/agentKey';

const shade = (hex, amount) => {
  const n = parseInt(hex.slice(1), 16);
  const f = (v) => Math.max(0, Math.min(255, Math.round(v + amount)));
  return `#${[(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => f(v).toString(16).padStart(2, '0')).join('')}`;
};

const HEAD_M = 'M33 40 C33 28 41 25 50 25 C59 25 67 28 67 40 L67 50 C67 58 60 66 50 66 C40 66 33 58 33 50 Z';
const HEAD_F = 'M34.5 40 C34.5 28 41.5 25.5 50 25.5 C58.5 25.5 65.5 28 65.5 40 L65.5 48 C65.5 59 58 66.5 50 66.5 C42 66.5 34.5 59 34.5 48 Z';

/** Hair is drawn in two layers: `back` behind the head, `front` over the forehead. */
function hairLayers(style, c, jacket) {
  const dark = shade(c, -28);
  const cap = <path d="M32 42 C31 24 42 18 50 18 C58 18 69 24 68 42 C66 34 60 30 50 30 C40 30 34 34 32 42 Z" fill={c} />;
  switch (style) {
    case 'long':
      return { back: <path d="M30 40 C27 21 40 15 50 15 C60 15 73 21 70 40 L75 82 L25 82 Z" fill={dark} />, front: cap };
    case 'bob':
      return { back: <path d="M30 40 C28 22 40 16 50 16 C60 16 72 22 70 40 L69 63 C60 67 40 67 31 63 Z" fill={dark} />, front: cap };
    case 'mohawk':
      return { back: null, front: (<><path d="M33 40 C33 32 40 29 50 29 C60 29 67 32 67 40 C62 34 38 34 33 40 Z" fill={dark} opacity="0.55" /><path d="M45 12 L55 12 L57 36 L43 36 Z" fill={c} /></>) };
    case 'buzz':
      return { back: null, front: <path d="M33 38 C33 28 41 25 50 25 C59 25 67 28 67 38 C62 32 38 32 33 38 Z" fill={c} opacity="0.75" /> };
    case 'bun':
      return { back: <circle cx="50" cy="14" r="7" fill={dark} />, front: cap };
    case 'spiky':
      return { back: null, front: <path d="M31 41 L33 21 L40 30 L44 14 L50 28 L56 14 L60 30 L67 21 L69 41 C62 32 38 32 31 41 Z" fill={c} /> };
    case 'slick':
      return { back: null, front: (<><path d="M32 42 C30 24 44 16 56 18 C66 20 70 30 68 42 C64 32 52 26 40 30 C36 32 33 36 32 42 Z" fill={c} /><path d="M40 24 C48 20 58 21 63 27" stroke={shade(c, 60)} strokeWidth="1.2" fill="none" opacity="0.7" /></>) };
    case 'afro':
      return { back: <circle cx="50" cy="33" r="25" fill={dark} />, front: <path d="M33 40 C32 28 41 22 50 22 C59 22 68 28 67 40 C64 33 36 33 33 40 Z" fill={c} /> };
    case 'ponytail':
      return { back: <path d="M64 30 C80 30 82 56 72 76 C74 56 70 44 62 40 Z" fill={dark} />, front: cap };
    case 'hood':
      return { back: <path d="M24 84 C20 40 31 12 50 12 C69 12 80 40 76 84 L66 84 C68 52 62 30 50 30 C38 30 32 52 34 84 Z" fill={jacket} stroke={shade(jacket, 40)} strokeWidth="0.8" />, front: null };
    case 'none':
      return { back: null, front: null };
    default:
      return { back: null, front: cap };
  }
}

function facialHair(kind, c) {
  const col = shade(c, -10);
  switch (kind) {
    case 'beard': return <path d="M34 53 C34 65 42 71 50 71 C58 71 66 65 66 53 C62 62 38 62 34 53 Z" fill={col} />;
    case 'longbeard': return <path d="M34 53 C33 70 42 84 50 86 C58 84 67 70 66 53 C62 63 38 63 34 53 Z" fill={col} />;
    case 'stubble': return <path d="M34 53 C34 65 42 70 50 70 C58 70 66 65 66 53 C62 62 38 62 34 53 Z" fill={col} opacity="0.32" />;
    case 'goatee': return <path d="M45 60 C46 68 54 68 55 60 C52 63 48 63 45 60 Z" fill={col} />;
    default: return null;
  }
}

function accessories(list, accent, jacket) {
  const out = [];
  const dark = '#111322';
  list.forEach((a) => {
    switch (a) {
      case 'visor':
        out.push(<g key={a}><rect x="32" y="42.5" width="36" height="8.5" rx="3" fill={accent} opacity="0.22" stroke={accent} strokeWidth="1" /><line x1="34" y1="46.7" x2="66" y2="46.7" stroke={accent} strokeWidth="0.6" opacity="0.8" /></g>); break;
      case 'glasses':
        out.push(<g key={a} fill="rgba(255,255,255,0.07)" stroke={accent} strokeWidth="1.1"><rect x="35.5" y="42.5" width="12" height="9" rx="3" /><rect x="52.5" y="42.5" width="12" height="9" rx="3" /><line x1="47.5" y1="46.5" x2="52.5" y2="46.5" /></g>); break;
      case 'headset':
        out.push(<g key={a}><path d="M31 46 C29 22 71 22 69 46" stroke={dark} strokeWidth="3.2" fill="none" /><rect x="27.5" y="43" width="6.5" height="13" rx="2.5" fill={dark} stroke={accent} strokeWidth="0.9" /><rect x="66" y="43" width="6.5" height="13" rx="2.5" fill={dark} stroke={accent} strokeWidth="0.9" /><path d="M30 56 Q34 65 45 62" stroke={dark} strokeWidth="2" fill="none" /><circle cx="45.5" cy="62" r="1.8" fill={accent} /></g>); break;
      case 'earpiece':
        out.push(<g key={a}><rect x="66.5" y="45" width="3.2" height="8" rx="1.4" fill={accent} /><path d="M69 53 C72 58 70 64 66 66" stroke={accent} strokeWidth="0.9" fill="none" opacity="0.8" /></g>); break;
      case 'mask':
        out.push(<g key={a}><path d="M35.5 53 L64.5 53 L62 67 C58 70 42 70 38 67 Z" fill={dark} stroke={accent} strokeWidth="1" /><g stroke={accent} strokeWidth="0.8" opacity="0.8"><line x1="43" y1="57" x2="43" y2="65" /><line x1="50" y1="57" x2="50" y2="65" /><line x1="57" y1="57" x2="57" y2="65" /></g></g>); break;
      case 'antenna':
        out.push(<g key={a}><line x1="62" y1="25" x2="68" y2="9" stroke={accent} strokeWidth="1.4" /><circle cx="68" cy="8" r="2.6" fill={accent} /></g>); break;
      case 'halo':
        out.push(<ellipse key={a} cx="50" cy="12" rx="15" ry="4.2" fill="none" stroke={accent} strokeWidth="1.6" opacity="0.95" />); break;
      case 'cap':
        out.push(<g key={a}><path d="M32 37 C32 18 68 18 68 37 Z" fill={accent} opacity="0.9" /><rect x="30" y="35" width="40" height="5" rx="2" fill={shade(accent, -60)} /></g>); break;
      case 'monocle':
        out.push(<g key={a}><circle cx="58" cy="46.8" r="6.2" fill="rgba(255,255,255,0.08)" stroke={accent} strokeWidth="1.3" /><path d="M63 51 C66 60 62 68 58 72" stroke={accent} strokeWidth="0.8" fill="none" opacity="0.8" /></g>); break;
      case 'cyberEye':
        out.push(<g key={a}><circle cx="42" cy="46.8" r="5.4" fill="none" stroke={accent} strokeWidth="1.2" /><circle cx="42" cy="46.8" r="2.2" fill={accent} /><path d="M36.6 46.8 L32 44" stroke={accent} strokeWidth="1" /></g>); break;
      case 'tie':
        out.push(<path key={a} d="M47 75 L53 75 L55 90 L50 95 L45 90 Z" fill={accent} opacity="0.92" />); break;
      case 'scarf':
        out.push(<path key={a} d="M35 67 C44 74 56 74 65 67 L67 77 C56 84 44 84 33 77 Z" fill={shade(accent, -30)} stroke={accent} strokeWidth="0.8" />); break;
      case 'cheekLines':
        out.push(<g key={a} stroke={accent} strokeWidth="0.9" opacity="0.9"><path d="M36 50 L41 52 L41 55" fill="none" /><circle cx="36" cy="50" r="0.9" fill={accent} /><path d="M64 50 L59 52 L59 55" fill="none" /><circle cx="64" cy="50" r="0.9" fill={accent} /></g>); break;
      case 'plates':
        out.push(<g key={a} fill="#2a2d40" stroke={accent} strokeWidth="0.8"><path d="M37 24 L63 24 L60 31 L40 31 Z" /><line x1="50" y1="24" x2="50" y2="31" /><rect x="33" y="40" width="3" height="10" /><rect x="64" y="40" width="3" height="10" /></g>); break;
      case 'gogglesUp':
        out.push(<g key={a}><rect x="31" y="29" width="38" height="6" rx="2" fill="#2b2d46" /><circle cx="41" cy="32" r="4.2" fill="rgba(255,255,255,0.1)" stroke={accent} strokeWidth="1.1" /><circle cx="59" cy="32" r="4.2" fill="rgba(255,255,255,0.1)" stroke={accent} strokeWidth="1.1" /></g>); break;
      default: break;
    }
  });
  return out;
}

const BROWS = {
  flat: ['M36 41 L46 41', 'M54 41 L64 41'],
  angled: ['M36 39.5 L46 42', 'M54 42 L64 39.5'],
  raised: ['M36 40.5 Q41 37.5 46 40.5', 'M54 40.5 Q59 37.5 64 40.5'],
};

/**
 * Procedural cyberpunk portrait for an agent, composed from its persona (presentation.avatar in the agent's YAML, via the catalog).
 * Pass `image` to show a real picture instead (cropped to the same hexagon).
 */
export const AgentAvatar = memo(function AgentAvatar({ agent, size = 64, image, active = false, className = '', title }) {
  const uid = useId().replace(/:/g, '');
  const key = typeof agent === 'string' ? agent.toLowerCase() : keyOf(agent);
  const { profileFor, departmentColor } = useCatalog();
  const profile = profileFor(key);
  const accent = departmentColor(agent?.department);
  const skin = SKIN_TONES[profile.skin];
  const skinShade = shade(skin, -34);
  const { back, front } = hairLayers(profile.hair, profile.hairColor, profile.jacket);
  const head = profile.gender === 'f' ? HEAD_F : HEAD_M;
  const eye = profile.eye;
  const brows = BROWS[profile.brow] || BROWS.flat;
  const hexagon = 'M50 2 L92 26 L92 74 L50 98 L8 74 L8 26 Z';
  const label = title || (typeof agent === 'object' ? `${agent.name || key} portrait` : `${key} portrait`);

  return (
    <svg
      className={`agent-avatar ${active ? 'is-active' : ''} ${className}`}
      width={size}
      height={size}
      viewBox="0 0 100 100"
      role="img"
      aria-label={label}
      data-agent={key}
    >
      <defs>
        <clipPath id={`clip-${uid}`}><path d={hexagon} /></clipPath>
        <radialGradient id={`bg-${uid}`} cx="50%" cy="38%" r="75%">
          <stop offset="0" stopColor={accent} stopOpacity="0.38" />
          <stop offset="1" stopColor="#07070d" stopOpacity="1" />
        </radialGradient>
        <filter id={`glow-${uid}`} x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="1.4" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
        <pattern id={`scan-${uid}`} width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="1" fill="#000" opacity="0.18" /></pattern>
      </defs>

      <g clipPath={`url(#clip-${uid})`}>
        {image ? (
          <image href={image} x="0" y="0" width="100" height="100" preserveAspectRatio="xMidYMid slice" />
        ) : (
          <>
            <rect width="100" height="100" fill={`url(#bg-${uid})`} />
            <g stroke={accent} opacity="0.16" strokeWidth="0.5"><line x1="0" y1="30" x2="100" y2="30" /><line x1="0" y1="70" x2="100" y2="70" /><line x1="30" y1="0" x2="30" y2="100" /><line x1="70" y1="0" x2="70" y2="100" /></g>
            {back}
            <path d="M8 100 C10 82 26 74 42 72 L50 80 L58 72 C74 74 90 82 92 100 Z" fill={profile.jacket} stroke={shade(profile.jacket, 36)} strokeWidth="0.8" />
            <path d="M42 72 L50 82 L58 72" fill="none" stroke={accent} strokeWidth="1.3" opacity="0.9" />
            <path d="M43 60 L57 60 L58 75 L50 80 L42 75 Z" fill={skinShade} />
            <path d={head} fill={skin} />
            <path d={head} fill="none" stroke={shade(skin, -55)} strokeWidth="0.6" opacity="0.5" />
            {facialHair(profile.facial, profile.hairColor)}
            {front}
            <g stroke={shade(profile.hairColor, 30)} strokeWidth="1.2" fill="none" strokeLinecap="round" opacity="0.9">
              {brows.map((d) => <path key={d} d={d} />)}
            </g>
            <g filter={`url(#glow-${uid})`} fill={eye}>
              <rect x="38.2" y="45.3" width="7.6" height="3.2" rx="1.4" />
              <rect x="54.2" y="45.3" width="7.6" height="3.2" rx="1.4" />
            </g>
            <path d="M45 59 Q50 61.2 55 59" fill="none" stroke={shade(skin, -70)} strokeWidth="1.1" strokeLinecap="round" />
            {accessories(profile.acc, accent, profile.jacket)}
            <rect width="100" height="100" fill={`url(#scan-${uid})`} />
          </>
        )}
      </g>
      <path d={hexagon} fill="none" stroke={active ? '#fcee09' : accent} strokeWidth={active ? 3.2 : 2.2} strokeLinejoin="round" />
      <path d="M50 2 L58 6.6 M50 98 L42 93.4" stroke="#fff" strokeWidth="1.4" opacity="0.55" strokeLinecap="round" />
    </svg>
  );
});
