import { describe, expect, it } from 'vitest';
import { agentLevel, byLevelDesc } from './agentLevel';

describe('agent level ordering', () => {
  it('uses the tier when set, else the capability count', () => {
    expect(agentLevel({ tier: 3 })).toBe(3);
    expect(agentLevel({ capabilities: ['a', 'b'] })).toBe(2);
    expect(agentLevel({})).toBe(1);
  });
  it('orders high level to low, then by name', () => {
    const agents = [
      { name: 'Luna', tier: 2 }, { name: 'Devon', tier: 3 }, { name: 'Arjun', tier: 3 }, { name: 'Zed', tier: 4 },
    ];
    expect(byLevelDesc(agents).map((a) => a.name)).toEqual(['Zed', 'Arjun', 'Devon', 'Luna']);
    expect(agents[0].name).toBe('Luna');
  });
});
