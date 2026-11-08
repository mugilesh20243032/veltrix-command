import React, { useEffect, useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen } from '@testing-library/react';
import { FxProvider } from '../../fx/FxContext';
import { BootSequence } from './BootSequence';

vi.mock('../../services/api', () => ({ api: { getHealth: vi.fn() } }));
import { api } from '../../services/api';

/** Re-renders its child every 200 ms with a NEW onComplete function, like App does on each telemetry tick. */
function NoisyParent({ done, agentCount = 38, socketConnected = true }) {
  const [tick, setTick] = useState(0);
  useEffect(() => { const t = setInterval(() => setTick((n) => n + 1), 200); return () => clearInterval(t); }, []);
  return (
    <FxProvider>
      <BootSequence agentCount={agentCount} socketConnected={socketConnected} onComplete={() => done(tick)} />
    </FxProvider>
  );
}


/** Tick the fake clock in small steps, each in its own act(): React must re-render (and schedule the next
 *  step's timer) between ticks, exactly as it does with a real clock. */
async function advance(ms, step = 100) {
  for (let t = 0; t < ms; t += step) {
    await act(async () => { await vi.advanceTimersByTimeAsync(step); });
  }
}

describe('BootSequence', () => {
  beforeEach(() => { vi.useFakeTimers(); window.localStorage.setItem('veltrix.fx', 'full'); });
  afterEach(() => { vi.useRealTimers(); });

  it('finishes even when the parent re-renders constantly (regression: timers restarted forever)', async () => {
    api.getHealth.mockResolvedValue({ version: '2.0.0' });
    const done = vi.fn();
    render(<NoisyParent done={done} />);
    await advance(9000);
    expect(done).toHaveBeenCalledTimes(1);
  });

  it('reports each real step it waited for', async () => {
    api.getHealth.mockResolvedValue({ version: '9.9.9' });
    render(<NoisyParent done={vi.fn()} />);
    await advance(3500);
    expect(screen.getByText('v9.9.9 ONLINE')).toBeInTheDocument();
    expect(screen.getByText('38 AGENTS SYNCED')).toBeInTheDocument();
    expect(screen.getByText('LIVE')).toBeInTheDocument();
  });

  it('tells the user when the backend is cold-starting, then connects once it answers', async () => {
    let calls = 0;
    api.getHealth.mockImplementation(() => (++calls < 6 ? Promise.reject(new Error('down')) : Promise.resolve({ version: '2.0.0' })));
    render(<NoisyParent done={vi.fn()} />);
    await advance(3300);
    expect(screen.getByText(/BACKEND IS WAKING UP/i)).toBeInTheDocument();
    await advance(6000);
    expect(screen.getByText('v2.0.0 ONLINE')).toBeInTheDocument();
  });

  it('does not trap the user behind an unreachable backend', async () => {
    api.getHealth.mockRejectedValue(new Error('unreachable'));
    const done = vi.fn();
    render(<NoisyParent done={done} agentCount={0} socketConnected={false} />);
    await advance(30000);
    expect(done).toHaveBeenCalled();
  });

  it('skips on any key press', async () => {
    api.getHealth.mockResolvedValue({ version: '2.0.0' });
    const done = vi.fn();
    render(<NoisyParent done={done} />);
    act(() => { window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })); });
    await advance(1200);
    expect(done).toHaveBeenCalled();
  });
});
