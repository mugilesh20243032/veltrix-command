import React, { useEffect, useState, useRef } from 'react';
import { createPortal } from 'react-dom';

export function Button({ 
  children, 
  variant = 'secondary', 
  className = '', 
  onClick, 
  disabled = false, 
  type = 'button',
  icon: Icon,
  ...props 
}) {
  const variantClass = variant === 'primary' 
    ? 'btn-primary' 
    : variant === 'danger' 
    ? 'btn-danger' 
    : 'btn-secondary';

  return (
    <button 
      type={type}
      className={`${variantClass} ${className}`}
      onClick={onClick}
      disabled={disabled}
      {...props}
    >
      {Icon && <span className="btn-icon">{Icon}</span>}
      {children}
    </button>
  );
}

export function Badge({ children, variant = 'healthy', className = '', ...props }) {
  const variantClass = `status-${variant}`;
  return (
    <span className={`status-badge ${variantClass} ${className}`} {...props}>
      {children}
    </span>
  );
}

export function StatusIndicator({ status = 'idle', label, className = '' }) {
  return (
    <div className={`status-badge status-${status} ${className}`}>
      <span className="status-dot-pulse">●</span>
      {label && <span>{label}</span>}
    </div>
  );
}

export function Metric({ label, value, sub, color, className = '' }) {
  return (
    <div className={`metric-container ${className}`}>
      {label && <div className="metric-label" style={color ? { color } : undefined}>{label}</div>}
      <div className="metric-val-row">
        <span className="metric-val" style={color ? { color } : undefined}>{value ?? '—'}</span>
        {sub && <span className="metric-sub">{sub}</span>}
      </div>
    </div>
  );
}

export function EmptyState({ icon = '📋', title, description, children, className = '' }) {
  return (
    <div className={`truthful-empty-state ${className}`}>
      {icon && <div className="empty-state-icon">{icon}</div>}
      {title && <div className="empty-state-title">{title}</div>}
      {description && <div className="empty-state-desc">{description}</div>}
      {children && <div style={{ marginTop: '16px' }}>{children}</div>}
    </div>
  );
}

export function Modal({ isOpen, onClose, title, children, maxWidth = '580px' }) {
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e) => {
      if (e.key === 'Escape' && onClose) onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  // Rendered through a portal: a modal inside an animated/filtered page would otherwise be positioned
  // relative to that page instead of the screen.
  return createPortal(
    <div className="modal-overlay" onClick={onClose}>
      <div 
        className="modal-dialog" 
        style={{ maxWidth }} 
        onClick={e => e.stopPropagation()}
      >
        <div className="modal-header">
          <div className="modal-title">{title}</div>
          <button 
            className="modal-close-btn" 
            onClick={onClose}
            aria-label="Close modal"
            title="Close (Esc)"
          >
            <svg width="12" height="12" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
              <line x1="1" y1="1" x2="13" y2="13" />
              <line x1="13" y1="1" x2="1" y2="13" />
            </svg>
          </button>
        </div>
        <div className="modal-body">
          {children}
        </div>
      </div>
    </div>,
    document.body
  );
}

export function Drawer({ isOpen, onClose, title, children, width = '380px' }) {
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e) => {
      if (e.key === 'Escape' && onClose) onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  return (
    <aside 
      className={`live-activity-drawer ${isOpen ? 'open' : ''}`}
      style={{ width }}
    >
      <div className="drawer-header">
        <div className="drawer-title">{title}</div>
        <button 
          className="drawer-close-btn" 
          onClick={onClose}
          aria-label="Close drawer"
          title="Close (Esc)"
        >
          <svg width="13" height="13" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
            <line x1="1" y1="1" x2="13" y2="13" />
            <line x1="13" y1="1" x2="1" y2="13" />
          </svg>
        </button>
      </div>
      <div className="drawer-body" style={{ flex: 1, overflowY: 'auto' }}>
        {children}
      </div>
    </aside>
  );
}

/**
 * AnimatedNumber
 * Smoothly interpolates numeric transitions via requestAnimationFrame (e.g. 56.2 -> 56.7).
 */
export function AnimatedNumber({ value, decimals = 1, duration = 650, fallback = '—' }) {
  const [displayValue, setDisplayValue] = useState(value);
  const previousValueRef = useRef(value);

  useEffect(() => {
    if (value === null || value === undefined || isNaN(value)) {
      setDisplayValue(fallback);
      return;
    }

    const startVal = typeof previousValueRef.current === 'number' && !isNaN(previousValueRef.current)
      ? previousValueRef.current
      : Number(value) || 0;
    const endVal = Number(value);
    previousValueRef.current = endVal;

    if (startVal === endVal) {
      setDisplayValue(endVal.toFixed(decimals));
      return;
    }

    const startTime = performance.now();
    let frameId;

    const updateValue = (currentTime) => {
      const elapsed = currentTime - startTime;
      const progress = Math.min(elapsed / duration, 1);
      // Quad ease-out
      const easeProgress = 1 - (1 - progress) * (1 - progress);
      const current = startVal + (endVal - startVal) * easeProgress;
      setDisplayValue(current.toFixed(decimals));

      if (progress < 1) {
        frameId = requestAnimationFrame(updateValue);
      }
    };

    frameId = requestAnimationFrame(updateValue);
    return () => cancelAnimationFrame(frameId);
  }, [value, decimals, duration, fallback]);

  return <span>{displayValue}</span>;
}

/**
 * LiveIndicator
 * Rhythmic pulsing live heartbeat badge.
 */
export function LiveIndicator({ label = 'LIVE', active = true, color = 'var(--color-success)' }) {
  return (
    <div className="live-indicator-badge">
      <span className="live-indicator-dot" style={{ backgroundColor: color }}>
        {active && <span className="live-indicator-ring" style={{ borderColor: color }} />}
      </span>
      {label && <span className="live-indicator-label">{label}</span>}
    </div>
  );
}

/**
 * DataStreamSparkline
 * SVG continuous mini-waveform visualizing real-time system activity.
 */
export function DataStreamSparkline({ 
  data = [12, 18, 14, 22, 19, 28, 24, 30, 25, 34, 28, 32], 
  color = 'var(--brand-primary)',
  height = 24,
  width = 120
}) {
  const points = data.length > 0 ? data : [10, 10, 10, 10];
  const max = Math.max(...points, 1);
  const min = Math.min(...points, 0);
  const range = max - min || 1;

  const pathCoords = points.map((val, idx) => {
    const x = (idx / (points.length - 1)) * width;
    const y = height - ((val - min) / range) * (height - 4) - 2;
    return `${x},${y}`;
  }).join(' ');

  return (
    <div className="datastream-sparkline" style={{ width, height }}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
        <defs>
          <linearGradient id={`sparkGrad-${color.replace(/[^a-zA-Z0-9]/g, '')}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.3" />
            <stop offset="100%" stopColor={color} stopOpacity="0" />
          </linearGradient>
        </defs>
        <polyline
          fill="none"
          stroke={color}
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={pathCoords}
          className="sparkline-line"
        />
        <circle 
          cx={(width)} 
          cy={height - ((points[points.length - 1] - min) / range) * (height - 4) - 2} 
          r="2.5" 
          fill={color} 
          className="sparkline-dot" 
        />
      </svg>
    </div>
  );
}

/**
 * PageTransition
 * Wrapper ensuring fast 180-220ms slide-fade on view activation.
 */
export function PageTransition({ children, className = '' }) {
  return (
    <div className={`page-slide-fade-wrapper ${className}`}>
      {children}
    </div>
  );
}

export { ErrorBoundary } from './ErrorBoundary';

