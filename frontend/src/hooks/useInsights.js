import { useEffect, useState } from 'react';

/**
 * Poll a read-only insights endpoint. `data` stays null until the first response and `error` is set
 * when the backend cannot be reached, so panels can say "unavailable" instead of showing stale claims.
 */
export function useInsights(fetcher, intervalMs = 15000) {
  const [state, setState] = useState({ data: null, error: null });

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const data = await fetcher();
        if (!cancelled) setState({ data, error: null });
      } catch (err) {
        if (!cancelled) setState((prev) => ({ data: prev.data, error: err }));
      }
    };
    load();
    const timer = window.setInterval(load, intervalMs);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [fetcher, intervalMs]);

  return state;
}
