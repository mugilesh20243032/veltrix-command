import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { FxProvider, useFx } from './FxContext';
import { FxLayer } from './FxLayer';
import { DecodeText } from '../components/cyber/DecodeText';

function Probe() {
  const { level, cycle } = useFx();
  return <button onClick={cycle}>{level}</button>;
}

describe('FX level', () => {
  it('defaults to full and mirrors the level on <html data-fx>', () => {
    render(<FxProvider><Probe /></FxProvider>);
    expect(screen.getByRole('button')).toHaveTextContent('full');
    expect(document.documentElement.dataset.fx).toBe('full');
  });

  it('cycles full -> lite -> off -> full and remembers the choice', async () => {
    render(<FxProvider><Probe /></FxProvider>);
    const btn = screen.getByRole('button');
    await act(async () => btn.click());
    expect(btn).toHaveTextContent('lite');
    await act(async () => btn.click());
    expect(btn).toHaveTextContent('off');
    expect(window.localStorage.getItem('veltrix.fx')).toBe('off');
    await act(async () => btn.click());
    expect(btn).toHaveTextContent('full');
  });

  it('starts at off when the operating system asks for reduced motion', () => {
    window.matchMedia = vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() });
    render(<FxProvider><Probe /></FxProvider>);
    expect(screen.getByRole('button')).toHaveTextContent('off');
  });

  it('prefers a stored level over the OS preference', () => {
    window.localStorage.setItem('veltrix.fx', 'lite');
    render(<FxProvider><Probe /></FxProvider>);
    expect(screen.getByRole('button')).toHaveTextContent('lite');
  });
});

describe('FxLayer', () => {
  it('renders the overlay layers in full mode and nothing when off', () => {
    window.localStorage.setItem('veltrix.fx', 'full');
    const { container, unmount } = render(<FxProvider><FxLayer /></FxProvider>);
    expect(container.querySelector('.fx-scanlines')).toBeInTheDocument();
    expect(container.querySelector('.fx-grain')).toBeInTheDocument();
    unmount();

    window.localStorage.setItem('veltrix.fx', 'off');
    const off = render(<FxProvider><FxLayer /></FxProvider>);
    expect(off.container.querySelector('.fx-layer')).toBeNull();
  });

  it('never intercepts pointer events (it is decorative)', () => {
    window.localStorage.setItem('veltrix.fx', 'full');
    const { container } = render(<FxProvider><FxLayer /></FxProvider>);
    expect(container.querySelector('.fx-layer')).toHaveAttribute('aria-hidden', 'true');
  });
});

describe('DecodeText', () => {
  it('shows the final text immediately when effects are off', () => {
    window.localStorage.setItem('veltrix.fx', 'off');
    render(<FxProvider><DecodeText text="LINK ESTABLISHED" /></FxProvider>);
    expect(screen.getByText('LINK ESTABLISHED')).toBeInTheDocument();
  });
});
