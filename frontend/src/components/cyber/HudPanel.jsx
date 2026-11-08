import React from 'react';

/**
 * A chamfered HUD panel with animated corner brackets and an optional header.
 * accent: 'yellow' | 'cyan' | 'pink' | 'red' | 'green'
 */
export function HudPanel({ title, subtitle, accent = 'yellow', actions, children, className = '', ...rest }) {
  return (
    <section className={`cp-panel cp-accent-${accent} ${className}`} {...rest}>
      <span className="cp-bracket cp-bracket-tl" />
      <span className="cp-bracket cp-bracket-br" />
      {(title || actions) && (
        <header className="cp-panel-head">
          <div className="cp-panel-titles">
            {title && <h3 className="cp-panel-title">{title}</h3>}
            {subtitle && <span className="cp-panel-sub">{subtitle}</span>}
          </div>
          {actions && <div className="cp-panel-actions">{actions}</div>}
        </header>
      )}
      <div className="cp-panel-body">{children}</div>
    </section>
  );
}
