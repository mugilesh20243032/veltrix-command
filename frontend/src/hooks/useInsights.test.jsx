import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useInsights } from './useInsights';

describe('useInsights', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('returns data once the first response arrives and keeps polling', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce({ n: 1 }).mockResolvedValue({ n: 2 });
    const { result } = renderHook(() => useInsights(fetcher, 1000));
    expect(result.current.data).toBeNull();
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(result.current.data).toEqual({ n: 1 });
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(result.current.data).toEqual({ n: 2 });
  });

  it('keeps the last good data and reports the error when the backend goes away', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce({ ok: true }).mockRejectedValue(new Error('offline'));
    const { result } = renderHook(() => useInsights(fetcher, 1000));
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(result.current.data).toEqual({ ok: true });
    expect(result.current.error).toBeInstanceOf(Error);
  });

  it('stops polling after unmount', async () => {
    const fetcher = vi.fn().mockResolvedValue({});
    const { unmount } = renderHook(() => useInsights(fetcher, 1000));
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    unmount();
    const before = fetcher.mock.calls.length;
    await vi.advanceTimersByTimeAsync(5000);
    expect(fetcher.mock.calls.length).toBe(before);
  });
});
