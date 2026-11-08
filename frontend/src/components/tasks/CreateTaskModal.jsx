import React, { useState } from 'react';
import { Modal } from '../common';
import { agentKey } from '../../utils/agentKey';

export function CreateTaskModal({ isOpen, onClose, onCreateTask, agents = [] }) {
  const [title, setTitle] = useState('');
  const [assignedTo, setAssignedTo] = useState('maya');

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!title.trim()) return;
    onCreateTask(title, assignedTo);
    setTitle('');
    onClose();
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Dispatch Autonomous Task" maxWidth="500px">
      <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <div>
          <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '6px' }}>
            Task Objective / Description:
          </label>
          <input 
            type="text" 
            className="search-input"
            placeholder="e.g. Audit API authentication and token security..."
            value={title}
            onChange={e => setTitle(e.target.value)}
            autoFocus
            required
          />
        </div>

        <div>
          <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '6px' }}>
            Assigned Specialist:
          </label>
          <select 
            className="search-input"
            value={assignedTo}
            onChange={e => setAssignedTo(e.target.value)}
          >
            {agents.length > 0 ? (
              agents.map(a => (
                <option key={a.id || agentKey(a)} value={agentKey(a)}>
                  {a.name || a.id} ({a.department || 'Agent'})
                </option>
              ))
            ) : (
              <>
                <option value="maya">Maya (Central Operations)</option>
                <option value="byte">Byte (LLM & Quantization)</option>
                <option value="shield">Shield (Cybersecurity)</option>
                <option value="tara">Tara (Frontend Specialist)</option>
                <option value="warren">Warren (Financial Markets)</option>
              </>
            )}
          </select>
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', marginTop: '8px' }}>
          <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary">Dispatch Task</button>
        </div>
      </form>
    </Modal>
  );
}
