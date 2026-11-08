import { WS_BASE, getToken } from './config';

/**
 * Live run events from /ws/runs (the caller's own runs only). Reconnects with a short back-off.
 * onEvent receives each event object as the server sent it.
 */
export function createRunSocket({ onEvent, onOpen, onClose }) {
  let ws = null;
  let timer = null;
  let closed = false;
  let attempt = 0;

  function connect() {
    if (closed) return;
    try {
      const token = getToken();
      ws = new WebSocket(`${WS_BASE}/ws/runs${token ? `?token=${encodeURIComponent(token)}` : ''}`);
      ws.onopen = () => { attempt = 0; if (onOpen) onOpen(); };
      ws.onmessage = (message) => {
        try {
          const event = JSON.parse(message.data);
          if (event && onEvent) onEvent(event);
        } catch (_) { /* ignore a malformed frame */ }
      };
      ws.onclose = () => {
        if (onClose) onClose();
        if (!closed) {
          attempt += 1;
          timer = setTimeout(connect, Math.min(1000 * attempt, 8000));
        }
      };
      ws.onerror = () => { /* onclose follows and handles the retry */ };
    } catch (_) {
      if (!closed) timer = setTimeout(connect, 3000);
    }
  }

  connect();
  return {
    close: () => {
      closed = true;
      if (timer) clearTimeout(timer);
      if (ws) ws.close();
    },
  };
}
