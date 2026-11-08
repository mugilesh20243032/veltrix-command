import { WS_BASE, getToken } from './config';

export { WS_BASE };

export function createTelemetrySocket({ onTelemetry, onEvents, onError, onClose }) {
  let ws = null;
  let reconnectTimer = null;
  let isIntentionallyClosed = false;

  function connect() {
    if (isIntentionallyClosed) return;

    try {
      const token = getToken();
      ws = new WebSocket(`${WS_BASE}/ws/telemetry${token ? `?token=${encodeURIComponent(token)}` : ''}`);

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
