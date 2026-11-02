import React, { useState } from 'react';
import { TaskCard } from './TaskCard';
import { CreateTaskModal } from './CreateTaskModal';
import { LiveIndicator } from '../common';

const TASK_STATUS_TABS = ['ALL', 'QUEUED', 'RUNNING', 'COMPLETED', 'FAILED'];

export function TaskCenter({
  tasks = [],
  filteredTasks = [],
  filterStatus = 'ALL',
  onSelectFilter,
  onCreateTask,
  onDeleteTask,
  onClearAllTasks,
  agents = []
}) {
  const [isModalOpen, setIsModalOpen] = useState(false);

  const handleClearAll = () => {
    if (window.confirm("Are you sure you want to clear all tasks from the execution board?")) {
      onClearAllTasks();
    }
  };

  const getStatusCount = (status) => {
    if (status === 'ALL') return tasks.length;
    return tasks.filter(t => (t.status || '').toUpperCase() === status).length;
  };

  const runningCount = getStatusCount('RUNNING');
  const queuedCount = getStatusCount('QUEUED');
  const completedCount = getStatusCount('COMPLETED');

  return (
    <div className="task-center-container">
      {/* Header & Controls */}
      <div className="task-center-header-row">
        <div>
          <div className="task-title-row">
            <h1 className="section-main-title">Autonomous Task Center</h1>
            <LiveIndicator 
              label={runningCount > 0 ? `${runningCount} ACTIVE TASK(S)` : 'DISPATCH ENGINE READY'} 
              color={runningCount > 0 ? 'var(--brand-primary)' : 'var(--color-success)'} 
            />
          </div>
          <p className="section-main-desc">
            Track, prioritize, and dispatch autonomous multi-step tasks across registered neural specialists with hardware validation.
          </p>
        </div>

        <div className="task-header-actions">
          <button className="btn-primary" onClick={() => setIsModalOpen(true)}>
            + Dispatch Task
          </button>
          {tasks.length > 0 && (
            <button className="task-delete-btn" onClick={handleClearAll} title="Clear completed tasks">
              Clear All Tasks
            </button>
          )}
        </div>
      </div>

      {/* Tactical Execution Board Metrics Bar */}
      <div className="task-tactical-metrics-bar">
        <div className="task-metric-pill">
          <span className="pill-dot total" />
          <span className="pill-label">Total Board:</span>
          <strong className="pill-val">{tasks.length}</strong>
        </div>
        <div className="task-metric-pill">
          <span className="pill-dot running" />
          <span className="pill-label">Running:</span>
          <strong className="pill-val" style={{ color: 'var(--brand-primary)' }}>{runningCount}</strong>
        </div>
        <div className="task-metric-pill">
          <span className="pill-dot queued" />
          <span className="pill-label">Queued:</span>
          <strong className="pill-val">{queuedCount}</strong>
        </div>
        <div className="task-metric-pill">
          <span className="pill-dot completed" />
          <span className="pill-label">Completed:</span>
          <strong className="pill-val" style={{ color: 'var(--color-success)' }}>{completedCount}</strong>
        </div>
      </div>

      {/* Task Status Filter Tabs */}
      <div className="task-status-tabs-row">
        {TASK_STATUS_TABS.map(tab => {
          const count = getStatusCount(tab);
          const isActive = filterStatus === tab;

          return (
            <button
              key={tab}
              className={`task-tab-btn ${isActive ? 'active' : ''}`}
              onClick={() => onSelectFilter(tab)}
            >
              <span>{tab.charAt(0) + tab.slice(1).toLowerCase()}</span>
              <span className="task-tab-count">{count}</span>
            </button>
          );
        })}
      </div>

      {/* Task Cards List or Active Empty State Terminal */}
      {filteredTasks.length === 0 ? (
        <div className="task-empty-state-card">
          <div className="golden-document-icon">
            <svg width="48" height="48" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path d="M12 8H30L38 16V40H12V8Z" fill="#141B23" stroke="#F59E0B" strokeWidth="2" strokeLinejoin="round" />
              <path d="M30 8V16H38" stroke="#F59E0B" strokeWidth="2" strokeLinejoin="round" />
              <line x1="18" y1="24" x2="30" y2="24" stroke="#F59E0B" strokeWidth="2" strokeLinecap="round" strokeOpacity="0.7" />
              <line x1="18" y1="30" x2="26" y2="30" stroke="#F59E0B" strokeWidth="2" strokeLinecap="round" strokeOpacity="0.7" />
              <path d="M8 14H10V44H34V46H8V14Z" fill="#F59E0B" fillOpacity="0.15" />
            </svg>
          </div>
          <h3 className="empty-state-title">Autonomous Execution Board Ready</h3>
          <p className="empty-state-desc">
            There are currently no active user tasks in the execution queue. Use the dispatch button above or ask Maya via voice command to assign autonomous work to any of the 38 specialists.
          </p>
          <div className="empty-state-terminal-status">
            <span>● 38 Specialists Online</span>
            <span>● VRAM Guard Active</span>
            <span>● Tool Dispatch Ready</span>
          </div>
          <button className="btn-primary" style={{ marginTop: '16px' }} onClick={() => setIsModalOpen(true)}>
            + Dispatch First Task
          </button>
        </div>
      ) : (
        <div className="tasks-cards-list">
          {filteredTasks.map(task => (
            <TaskCard 
              key={task.task_id || task.id} 
              task={task} 
              onDelete={onDeleteTask} 
            />
          ))}
        </div>
      )}

      {/* Dispatch Modal */}
      {isModalOpen && (
        <CreateTaskModal 
          isOpen={isModalOpen}
          onClose={() => setIsModalOpen(false)}
          onCreate={onCreateTask}
          agents={agents}
        />
      )}
    </div>
  );
}
