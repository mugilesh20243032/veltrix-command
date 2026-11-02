import React from 'react';

export function SpecialistRecommendations({ recommendedAgents = [], onSelectSpecialist }) {
  if (!recommendedAgents || !Array.isArray(recommendedAgents) || recommendedAgents.length === 0) {
    return null;
  }

  return (
    <div className="specialists-carousel-card">
      <div className="specialists-card-title">
        <span>💡 RECOMMENDED SPECIALISTS FOR THIS INSTRUCTION</span>
      </div>
      <div className="specialists-cards-scroll">
        {recommendedAgents.map((item, i) => {
          const isObj = typeof item === 'object' && item !== null;
          const key = (isObj ? (item.agent_key || item.key || item.name) : String(item || '')).toLowerCase();
          const name = isObj ? (item.name || item.agent_key || key) : String(item || '').toUpperCase();
          const dept = isObj ? (item.department || 'Specialist') : 'Specialist';
          const role = isObj ? (item.role || item.why_introduced || `Specialist in ${key}`) : `Click to handoff directly to ${key}.`;
          const initial = name ? name.slice(0, 1).toUpperCase() : 'S';

          return (
            <div 
              key={key || i} 
              className="specialist-mini-card"
              onClick={() => onSelectSpecialist && onSelectSpecialist(item)}
            >
              <div className="specialist-mini-top">
                <div className="specialist-mini-avatar">{initial}</div>
                <div>
                  <div className="specialist-mini-name">{name}</div>
                  <div className="specialist-mini-dept">{dept}</div>
                </div>
              </div>
              <div className="specialist-mini-role">{role}</div>
              <button 
                type="button" 
                className="specialist-handoff-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  if (onSelectSpecialist) onSelectSpecialist(item);
                }}
              >
                Connect to {name} →
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
