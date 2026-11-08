import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { FALLBACK_PROFILE, SKIN_TONES, normalizeProfile } from './agentProfiles';
import { fallbackDepartmentColor } from './departments';
import { CatalogProvider, useCatalog } from '../context/CatalogContext';
import { browserVoiceFor, DEFAULT_BROWSER_VOICE, setCatalog } from '../services/catalogStore';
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

const CATALOG = {
  agents: [
    { key: 'nova', name: 'Nova', department: 'World Intelligence',
      presentation: { avatar: { gender: 'f', skin: 3, hair: 'bob', hairColor: '#1fe0c0', facial: 'none', eye: '#1fe0c0', jacket: '#0f2a28', brow: 'raised', acc: ['earpiece'] },
        browser_voice: { gender: 'female', voiceKeywords: ['aria'], pitch: 1.0, rate: 1.0 } } },
    { key: 'plain', name: 'Plain', department: 'Creative', presentation: {} },
  ],
  departments: [{ name: 'World Intelligence', color: '#1fe0c0' }],
  tools: [{ name: 'web_search', label: 'Web search', status: 'ready' }],
};

function Probe() {
  const { profileFor, departmentColor, toolLabel, loaded } = useCatalog();
  return (
    <div>
      <span data-testid="loaded">{String(loaded)}</span>
      <span data-testid="hair">{profileFor('Nova').hair}</span>
      <span data-testid="fallback-hair">{profileFor('plain').hair}</span>
      <span data-testid="color">{departmentColor('World Intelligence')}</span>
      <span data-testid="unknown-color">{departmentColor('Nowhere', 2)}</span>
      <span data-testid="tool">{toolLabel('web_search')}</span>
      <span data-testid="unknown-tool">{toolLabel('mystery')}</span>
    </div>
  );
}

describe('catalog-driven presentation', () => {
  it('draws agents from the catalog and colours departments from it', () => {
    render(<CatalogProvider initial={CATALOG}><Probe /></CatalogProvider>);
    expect(screen.getByTestId('loaded').textContent).toBe('true');
    expect(screen.getByTestId('hair').textContent).toBe('bob');
    expect(screen.getByTestId('color').textContent).toBe('#1fe0c0');
    expect(screen.getByTestId('tool').textContent).toBe('Web search');
  });

  it('falls back safely when an agent has no portrait, a department or tool is unknown, or no catalog exists', () => {
    render(<CatalogProvider initial={CATALOG}><Probe /></CatalogProvider>);
    expect(screen.getByTestId('fallback-hair').textContent).toBe(FALLBACK_PROFILE.hair);
    expect(screen.getByTestId('unknown-color').textContent).toBe(fallbackDepartmentColor(2));
    expect(screen.getByTestId('unknown-tool').textContent).toBe('mystery');
  });

  it('works with no provider at all (before the catalog loads)', () => {
    render(<Probe />);
    expect(screen.getByTestId('loaded').textContent).toBe('false');
    expect(screen.getByTestId('hair').textContent).toBe(FALLBACK_PROFILE.hair);
  });

  it('normalizes partial or invalid portrait data instead of breaking the renderer', () => {
    expect(normalizeProfile(undefined)).toBe(FALLBACK_PROFILE);
    expect(normalizeProfile({ hair: 'afro' }).acc).toEqual([]);
    expect(normalizeProfile({ skin: 99 }).skin).toBe(FALLBACK_PROFILE.skin);
    expect(normalizeProfile({ skin: 6 }).skin).toBeLessThan(SKIN_TONES.length);
  });

  it('serves the browser-voice fallback from the catalog, with a neutral default otherwise', () => {
    setCatalog(CATALOG);
    expect(browserVoiceFor('Nova').voiceKeywords).toEqual(['aria']);
    expect(browserVoiceFor('plain')).toBe(DEFAULT_BROWSER_VOICE);
    setCatalog(null);
    expect(browserVoiceFor('nova')).toBe(DEFAULT_BROWSER_VOICE);
  });
});
