import React from 'react';
import { Drawer } from '../common';

export function TelemetryStream({ isOpen, onClose, events = [] }) {
  return (
    <Drawer
      isOpen={isOpen}
      onClose={onClose}
      title="⚡ Live Telemetry Event Stream"
      width="380px"
    >
      <div className="drawer-events-list">
        {events.length === 0 ? (
          <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: '36px 0', fontSize: '0.82rem' }}>
            Awaiting real-time telemetry events from WebSocket...
          </div>
        ) : (
          events.map((e, idx) => (
            <div key={idx} className="drawer-event-item">
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.72rem', fontFamily: 'var(--font-mono)' }}>
                <span style={{ color: 'var(--brand-primary)', fontWeight: 600 }}>
                  {e.event_type || 'system.event'}
                </span>
                <span style={{ color: 'var(--text-dim)' }}>
                  {e.timestamp ? new Date(e.timestamp).toLocaleTimeString() : 'now'}
                </span>
              </div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', marginTop: '4px', lineHeight: 1.35 }}>
                {e.data ? JSON.stringify(e.data).slice(0, 110) : (e.message || 'System heart-beat')}
              </div>
            </div>
          ))
        )}
      </div>
    </Drawer>
  );
}
