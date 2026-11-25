import React from 'react';
import { Badge } from '../common';

export function TaskCard({ task, onDelete }) {
  const taskId = task.task_id || task.id;
  const status = (task.status || 'QUEUED').toUpperCase();
  const isRunning = status === 'RUNNING';
  const isCompleted = status === 'COMPLETED';

  const getStatusVariant = (st) => {
    switch (st) {
      case 'COMPLETED': return 'healthy';
      case 'RUNNING': return 'active';
      case 'FAILED': return 'danger';
      default: return 'idle';
    }
  };

  // A task nobody owns says so; it used to read "Maya Orchestrator", which looked like Maya was working on it.
  const assignedInitial = task.assigned_to ? task.assigned_to.slice(0, 1).toUpperCase() : '?';

  return (
    <div className={`task-item-card ${isRunning ? 'running' : ''} ${isCompleted ? 'completed' : ''}`}>
      {/* Top Animated Progress Indicator for Running Tasks */}
      {isRunning && <div className="task-running-progress-line" />}

      <div className="task-content-main">
        <div className="task-card-header-row">
          <div className="task-title-group">
            <div className="task-title">{task.title}</div>
            <div className="task-meta-row">
              <span>ID: <code className="task-id-code">{taskId}</code></span>
              <span className="task-assigned-tag">
                <span className="specialist-avatar-mini">{assignedInitial}</span>
                <span>{task.assigned_to || 'Unassigned'}</span>
              </span>
            </div>
          </div>

          <div className="task-card-actions-right">
            <Badge variant={getStatusVariant(status)}>
              {isRunning && <span className="running-dot" />}
              {status}
            </Badge>
            <button 
              className="task-delete-btn" 
              onClick={() => onDelete(taskId)}
              title="Delete task from execution board"
            >
              ✕
            </button>
          </div>
        </div>

        {/* Tactical Stage Flow Bar */}
        <div className="task-stage-breadcrumbs">
          <span className="stage-step completed">DISPATCH</span>
          <span className="stage-arrow">→</span>
          <span className={`stage-step ${status === 'QUEUED' ? 'active' : (isRunning || isCompleted ? 'completed' : 'standby')}`}>
            QUEUED
          </span>
          <span className="stage-arrow">→</span>
          <span className={`stage-step ${isRunning ? 'active' : (isCompleted ? 'completed' : 'standby')}`}>
            EXECUTION
          </span>
          <span className="stage-arrow">→</span>
          <span className={`stage-step ${isCompleted ? 'completed' : 'standby'}`}>
            COMPLETED
          </span>
        </div>
      </div>
    </div>
  );
}
