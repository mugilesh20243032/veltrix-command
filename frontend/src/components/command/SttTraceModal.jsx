import React from 'react';
import { Modal } from '../common';

export function SttTraceModal({ isOpen, onClose, sttTrace }) {
  if (!isOpen) return null;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="🔬 Faster-Whisper Local STT Trace"
      maxWidth="560px"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div style={{ 
          background: 'var(--surface-elevated)', 
          padding: '14px', 
          borderRadius: 'var(--radius-md)', 
          border: '1px solid var(--border-subtle)',
          fontFamily: 'var(--font-mono)',
          fontSize: '0.8rem',
          display: 'flex',
          flexDirection: 'column',
          gap: '8px'
        }}>
          <div>
            <strong style={{ color: 'var(--brand-primary)' }}>RAW TRANSCRIPT:</strong>{' '}
            <span>{sttTrace?.raw || '—'}</span>
          </div>
          <div>
            <strong style={{ color: 'var(--color-success)' }}>NORMALIZED TRANSCRIPT:</strong>{' '}
            <span>{sttTrace?.normalized || '—'}</span>
          </div>
          <div>
            <strong style={{ color: 'var(--color-info)' }}>MODEL:</strong>{' '}
            <span>{sttTrace?.model || '—'}</span>
          </div>
          <div>
            <strong style={{ color: 'var(--color-warning)' }}>DEVICE / COMPUTE:</strong>{' '}
            <span>{sttTrace?.device ? `${sttTrace.device} (${sttTrace.compute_type})` : 'Awaiting initialization'}</span>
          </div>
          <div>
            <strong style={{ color: 'var(--brand-primary)' }}>PROCESSING LATENCY:</strong>{' '}
            <span>{sttTrace?.processing_ms !== null && sttTrace?.processing_ms !== undefined ? `${sttTrace.processing_ms} ms` : '—'}</span>
          </div>
        </div>

        <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
          Local Faster-Whisper execution pipeline is active. Zero audio leaves this host environment.
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '6px' }}>
          <button className="btn-secondary" onClick={onClose}>
            Close Diagnostics
          </button>
        </div>
      </div>
    </Modal>
  );
}
