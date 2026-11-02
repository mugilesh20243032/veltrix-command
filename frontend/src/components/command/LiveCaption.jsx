import React from 'react';

export function LiveCaption({ liveCaption = '', highlightWordIdx = -1 }) {
  const sanitized = liveCaption ? liveCaption.replace(/\[emotion:\s*[^\]]+\]/gi, '').trim() : '';
  const words = sanitized ? sanitized.split(/\s+/) : [];

  return (
    <div className="live-caption-container">
      <p className="live-caption-text">
        {words.map((w, idx) => (
          <span key={idx} className={idx === highlightWordIdx ? 'highlighted-word' : ''}>
            {w}{' '}
          </span>
        ))}
      </p>
    </div>
  );
}
