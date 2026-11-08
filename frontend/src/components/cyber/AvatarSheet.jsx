import React, { useEffect, useState } from 'react';
import { AgentAvatar } from './AgentAvatar';
import { api } from '../../services/api';

/** Gallery of every agent portrait (open the app with ?avatars=1). Handy for reviewing the casting. */
export function AvatarSheet() {
  const [agents, setAgents] = useState([]);
  useEffect(() => { api.getAgents().then(setAgents).catch(() => setAgents([])); }, []);
  const sorted = [...agents].sort(
    (a, b) => String(a.department).localeCompare(String(b.department)) || String(a.name).localeCompare(String(b.name)),
  );
  return (
    <div className="avatar-sheet">
      <h1>VELTRIX // OPERATOR PORTRAITS <small>{agents.length} agents</small></h1>
      <div className="avatar-sheet-grid">
        {sorted.map((a) => (
          <figure key={a.id} className="avatar-sheet-item">
            <AgentAvatar agent={a} size={132} />
            <figcaption><b>{a.name}</b><span>{a.department}</span><em>{a.role}</em></figcaption>
          </figure>
        ))}
      </div>
    </div>
  );
}
