import { describe, expect, it } from 'vitest';
import { AGENT_PROFILES, SKIN_TONES, profileFor } from './agentProfiles';
import { DEPARTMENT_COLORS, departmentColor } from './departments';
import { agentKey } from '../utils/agentKey';

describe('agentKey', () => {
  it('prefers the routing key over the database UUID', () => {
    expect(agentKey({ id: '2a46c534-8d27-42c4-a5d0-19fcb71a3d48', agent_key: 'Luna', name: 'Luna' })).toBe('luna');
  });
  it('falls back to id, then name, and tolerates nothing', () => {
    expect(agentKey({ id: 'MAYA' })).toBe('maya');
    expect(agentKey({ name: 'Byte' })).toBe('byte');
    expect(agentKey(undefined)).toBe('');
  });
});

describe('agent portraits config', () => {
  const HAIR = ['short', 'long', 'bob', 'mohawk', 'buzz', 'bun', 'spiky', 'slick', 'afro', 'ponytail', 'hood', 'none'];
  const FACIAL = ['none', 'stubble', 'beard', 'goatee', 'longbeard'];
  const BROWS = ['flat', 'angled', 'raised'];
  const ACC = ['visor', 'glasses', 'headset', 'earpiece', 'mask', 'antenna', 'halo', 'cap', 'monocle', 'cyberEye', 'tie', 'scarf', 'cheekLines', 'plates', 'gogglesUp'];

  it('describes all 38 agents', () => {
    expect(Object.keys(AGENT_PROFILES)).toHaveLength(38);
  });

  it('only uses values the renderer understands', () => {
    Object.entries(AGENT_PROFILES).forEach(([key, p]) => {
      expect(['f', 'm'], key).toContain(p.gender);
      expect(p.skin, key).toBeGreaterThanOrEqual(0);
      expect(p.skin, key).toBeLessThan(SKIN_TONES.length);
      expect(HAIR, key).toContain(p.hair);
      expect(FACIAL, key).toContain(p.facial);
      expect(BROWS, key).toContain(p.brow);
      p.acc.forEach((a) => expect(ACC, `${key}:${a}`).toContain(a));
    });
  });

  it('gives every agent a visually distinct look', () => {
    const signatures = Object.values(AGENT_PROFILES).map((p) => JSON.stringify([p.gender, p.skin, p.hair, p.hairColor, p.facial, p.eye, p.acc]));
    expect(new Set(signatures).size).toBe(signatures.length);
  });

  it('matches the voice roster genders for the renamed agents', () => {
    expect(AGENT_PROFILES.echo.gender).toBe('m');    // Ethan
    expect(AGENT_PROFILES.writer.gender).toBe('m');  // Wesley
    expect(AGENT_PROFILES.story.gender).toBe('f');   // Stella
    expect(AGENT_PROFILES.maya.gender).toBe('f');
  });

  it('falls back safely for an unknown agent', () => {
    expect(profileFor('nobody')).toBeTruthy();
    expect(profileFor(undefined)).toBeTruthy();
  });
});

describe('department colours', () => {
  it('has a colour for each of the 8 departments and a fallback', () => {
    expect(Object.keys(DEPARTMENT_COLORS)).toHaveLength(8);
    expect(departmentColor('Engineering')).toBe('#ff8a1f');
    expect(departmentColor('Unknown dept', 2)).toMatch(/^#[0-9a-f]{6}$/);
  });
});
