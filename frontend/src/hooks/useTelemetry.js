import { useState, useEffect } from 'react';
import { api } from '../services/api';

export function useTelemetry(socketTelemetry) {
  const [telemetry, setTelemetry] = useState({
    cpu_percent: null,
    ram_percent: null,
    ram_used_gb: null,
    ram_total_gb: null,
    gpu: null, // { name, utilization_percent, memory_used_gb, memory_total_gb, memory_percent, temperature_c }
    active_connections: null
  });

  // 1. Initial REST fetch on mount
  useEffect(() => {
    let mounted = true;
    api.getTelemetry()
      .then(data => {
        if (!mounted || !data || typeof data !== 'object') return;
        setTelemetry(prev => ({
          ...prev,
          cpu_percent: typeof data.cpu_percent === 'number' ? data.cpu_percent : prev.cpu_percent,
          ram_percent: typeof data.ram_percent === 'number' ? data.ram_percent : prev.ram_percent,
          ram_used_gb: typeof data.ram_used_gb === 'number' ? data.ram_used_gb : prev.ram_used_gb,
          ram_total_gb: typeof data.ram_total_gb === 'number' ? data.ram_total_gb : prev.ram_total_gb,
          gpu: data.gpu || prev.gpu
        }));
      })
      .catch(err => {
        console.warn('[Telemetry Hook] REST initial fetch fallback notice:', err);
      });

    return () => { mounted = false; };
  }, []);

  // 2. Real-time updates from WebSocket
  useEffect(() => {
    if (!socketTelemetry) return;
    setTelemetry({
      cpu_percent: typeof socketTelemetry.cpu_percent === 'number' ? socketTelemetry.cpu_percent : null,
      ram_percent: typeof socketTelemetry.ram_percent === 'number' ? socketTelemetry.ram_percent : null,
      ram_used_gb: typeof socketTelemetry.ram_used_gb === 'number' ? socketTelemetry.ram_used_gb : null,
      ram_total_gb: typeof socketTelemetry.ram_total_gb === 'number' ? socketTelemetry.ram_total_gb : null,
      gpu: socketTelemetry.gpu || null,
      active_connections: typeof socketTelemetry.active_connections === 'number' ? socketTelemetry.active_connections : null
    });
  }, [socketTelemetry]);

  return telemetry;
}
