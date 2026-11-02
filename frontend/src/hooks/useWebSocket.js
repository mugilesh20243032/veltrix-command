import { useState, useEffect, useCallback } from 'react';
import { createTelemetrySocket } from '../services/websocket';

export function useWebSocket() {
  const [telemetryData, setTelemetryData] = useState(null);
  const [events, setEvents] = useState([]);
  const [isConnected, setIsConnected] = useState(false);

  useEffect(() => {
    const client = createTelemetrySocket({
      onTelemetry: (t) => {
        setIsConnected(true);
        setTelemetryData(t);
      },
      onEvents: (evts) => {
        setEvents(evts);
      },
      onError: () => {
        setIsConnected(false);
      },
      onClose: () => {
        setIsConnected(false);
      }
    });

    return () => client.close();
  }, []);

  return {
    telemetryData,
    events,
    isConnected
  };
}
