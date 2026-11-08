import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { FxProvider } from '../fx/FxContext';
import { AgentCard } from './agents/AgentCard';
import { AgentAvatar } from './cyber/AgentAvatar';
import { EventTicker } from './cyber/EventTicker';
import { Modal } from './common';

const luna = {
  id: '2a46c534-8d27-42c4-a5d0-19fcb71a3d48', agent_key: 'luna', name: 'Luna',
  department: 'World Intelligence', role: 'Scientific Research Specialist', capabilities: ['science_summarization'],
};

describe('AgentCard', () => {
  it('opens the profile when the card itself is clicked', () => {
    const onInspect = vi.fn(); const onConnect = vi.fn();
    render(<AgentCard agent={luna} onInspect={onInspect} onConnect={onConnect} />);
    fireEvent.click(screen.getByRole('button', { name: /open profile of luna/i }));
    expect(onInspect).toHaveBeenCalledWith(luna);
    expect(onConnect).not.toHaveBeenCalled();
  });

  it('connects with the routing key, never the database UUID, and does not also open the profile', () => {
    const onInspect = vi.fn(); const onConnect = vi.fn();
    render(<AgentCard agent={luna} onInspect={onInspect} onConnect={onConnect} />);
    fireEvent.click(screen.getByText(/connect & speak/i));
    expect(onConnect).toHaveBeenCalledWith('luna');
    expect(onInspect).not.toHaveBeenCalled();
  });

  it('is keyboard accessible', () => {
    const onInspect = vi.fn();
    render(<AgentCard agent={luna} onInspect={onInspect} onConnect={vi.fn()} />);
    fireEvent.keyDown(screen.getByRole('button', { name: /open profile of luna/i }), { key: 'Enter' });
    expect(onInspect).toHaveBeenCalledWith(luna);
  });

  it('shows the agent portrait', () => {
    const { container } = render(<AgentCard agent={luna} onInspect={vi.fn()} onConnect={vi.fn()} />);
    expect(container.querySelector('svg.agent-avatar[data-agent="luna"]')).toBeInTheDocument();
  });
});

describe('AgentAvatar', () => {
  it('draws a different portrait for different agents', () => {
    const a = render(<AgentAvatar agent={{ agent_key: 'warren', department: 'Business / Economics' }} />).container.innerHTML;
    const b = render(<AgentAvatar agent={{ agent_key: 'byte', department: 'AI / Technology' }} />).container.innerHTML;
    expect(a).not.toEqual(b);
  });

  it('is exposed to assistive tech and accepts a string key', () => {
    const { container } = render(<AgentAvatar agent="maya" />);
    expect(container.querySelector('svg')).toHaveAttribute('role', 'img');
    expect(container.querySelector('svg')).toHaveAttribute('data-agent', 'maya');
  });

  it('uses a supplied photo instead of the generated face', () => {
    const { container } = render(<AgentAvatar agent="maya" image="/maya.jpg" />);
    expect(container.querySelector('image')).toHaveAttribute('href', '/maya.jpg');
    expect(container.querySelector('ellipse')).toBeNull();
  });
});

describe('Modal', () => {
  it('renders through a portal so an animated/filtered ancestor cannot trap it', () => {
    const { container } = render(
      <div style={{ filter: 'blur(0px)', transform: 'translateX(0)' }}>
        <Modal isOpen onClose={() => {}} title="Agent Profile">content</Modal>
      </div>,
    );
    const overlay = document.querySelector('.modal-overlay');
    expect(overlay).toBeInTheDocument();
    expect(overlay.parentElement).toBe(document.body);
    expect(container.querySelector('.modal-overlay')).toBeNull();
  });

  it('closes on Escape and on backdrop click', () => {
    const onClose = vi.fn();
    render(<Modal isOpen onClose={onClose} title="T">x</Modal>);
    fireEvent.keyDown(window, { key: 'Escape' });
    fireEvent.click(document.querySelector('.modal-overlay'));
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});

describe('EventTicker', () => {
  it('lists recent events, newest first, in a seamlessly looping track', () => {
    const events = [{ source: 'nova', event_type: 'agent.background_task.completed' }, { source: 'warren', type: 'task.created' }];
    const { container } = render(<EventTicker events={events} connected />);
    expect(screen.getAllByText(/WARREN ▸ task.created/).length).toBe(2);   // duplicated for the marquee loop
    expect(container.querySelector('.ticker-live')).toHaveTextContent('LIVE');
    const chips = container.querySelectorAll('.ticker-group')[0].querySelectorAll('.ticker-chip');
    expect(chips[0]).toHaveTextContent('WARREN');
  });

  it('says so when the stream is offline', () => {
    const { container } = render(<EventTicker events={[]} connected={false} />);
    expect(container.querySelector('.ticker-live')).toHaveTextContent('OFFLINE');
    expect(screen.getAllByText(/OFFLINE ▸ RECONNECTING/i).length).toBeGreaterThan(0);
  });
});

// keep the unused provider import honest: components above read the FX level through context defaults
void FxProvider;
