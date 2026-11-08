import React, { useMemo } from 'react';

/**
 * Bottom status strip: a continuously scrolling feed of the latest backend events.
 * The track is duplicated so the CSS marquee loops seamlessly. Hover pauses it.
 */
export function EventTicker({ events = [], connected = false }) {
  const items = useMemo(() => {
    const recent = events.slice(-14).reverse();
    return recent.map((e, i) => {
      const type = (e.event_type || e.type || 'event').replace(/^agent\./, '');
      const source = (e.source || e.agent || 'system').toString().toUpperCase();
      return { key: `${e.id || i}-${i}`, label: `${source} ▸ ${type}` };
    });
  }, [events]);

  const track = items.length ? items : [{ key: 'idle', label: connected ? 'STREAM ONLINE ▸ AWAITING EVENTS' : 'TELEMETRY LINK OFFLINE ▸ RECONNECTING' }];

  return (
    <footer className="event-ticker" aria-label="Live event stream">
      <div className={`ticker-live ${connected ? 'on' : ''}`}><i />{connected ? 'LIVE' : 'OFFLINE'}</div>
      <div className="ticker-window">
        <div className="ticker-track" style={{ '--dur': `${Math.max(24, track.length * 6)}s` }}>
          {[0, 1].map((copy) => (
            <div className="ticker-group" key={copy} aria-hidden={copy === 1}>
              {track.map((it) => <span className="ticker-chip" key={`${copy}-${it.key}`}>{it.label}</span>)}
            </div>
          ))}
        </div>
      </div>
    </footer>
  );
}
