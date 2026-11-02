const isPort3000 = typeof window !== 'undefined' && window.location.port === '3000';
export const WS_BASE = isPort3000 
  ? 'ws://localhost:8000' 
  : `${typeof window !== 'undefined' && window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${typeof window !== 'undefined' ? window.location.host : 'localhost:8000'}`;

export function createTelemetrySocket({ onTelemetry, onEvents, onError, onClose }) {
  let ws = null;
  let reconnectTimer = null;
  let isIntentionallyClosed = false;

  function connect() {
    if (isIntentionallyClosed) return;

    try {
      ws = new WebSocket(`${WS_BASE}/ws/telemetry`);

      ws.onopen = () => {
        // Connection established
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.telemetry && onTelemetry) {
            onTelemetry(data.telemetry);
          }
          if (data.recent_events && Array.isArray(data.recent_events) && onEvents) {
            onEvents(data.recent_events);
          }
        } catch (err) {
          console.warn('[Telemetry WS] Parse error:', err);
        }
      };

      ws.onerror = (err) => {
        if (onError) onError(err);
      };

      ws.onclose = () => {
        if (onClose) onClose();
        if (!isIntentionallyClosed) {
          reconnectTimer = setTimeout(connect, 3000);
        }
      };
    } catch (err) {
      if (onError) onError(err);
      if (!isIntentionallyClosed) {
        reconnectTimer = setTimeout(connect, 3000);
      }
    }
  }

  connect();

  return {
    close: () => {
      isIntentionallyClosed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws) ws.close();
    }
  };
}
