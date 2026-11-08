import React from 'react';
import { useFx } from './FxContext';

/** Decorative overlay: never intercepts input and is removed entirely when effects are off. */
export function FxLayer() {
  const { level } = useFx();
  if (level === 'off') return null;
  return (
    <div className="fx-layer" aria-hidden="true">
      <div className="fx-scanlines" />
      {level === 'full' && <div className="fx-beam" />}
      {level === 'full' && <div className="fx-grain" />}
      <div className="fx-vignette" />
      <div className="fx-aberration" />
    </div>
  );
}
