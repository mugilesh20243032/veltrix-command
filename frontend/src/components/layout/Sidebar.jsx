import React from 'react';
import { motion } from 'framer-motion';
import { Oscilloscope } from '../cyber/Oscilloscope';
import { NAVIGATION_SECTIONS } from '../../config/navigation';

export function Sidebar({ 
  activeTab, 
  onSelectTab, 
  isCollapsed, 
  isMobileOpen = false,
  onCloseMobile,
  onToggleCollapse, 
  agentCount = 0, 
  taskCount = 0,
  audioLevel = 0
}) {
  const getBadgeValue = (showBadge) => {
    if (showBadge === 'agents') {
      return agentCount > 0 ? agentCount : '—';
    }
    if (showBadge === 'tasks') {
      return taskCount > 0 ? taskCount : null;
    }
    return null;
  };

  return (
    <>
    <div className={`sidebar-backdrop ${isMobileOpen ? 'show' : ''}`} onClick={onCloseMobile} aria-hidden="true" />
    <aside className={`sidebar ${isCollapsed ? 'collapsed' : ''} ${isMobileOpen ? 'mobile-open' : ''}`}>
      <div className="sidebar-brand" onClick={() => onSelectTab('command')}>
        <div className="brand-chevron-logo">
          <svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M16 2L29 9.5V22.5L16 30L3 22.5V9.5L16 2Z" stroke="#F59E0B" strokeWidth="2.2" strokeLinejoin="round" />
            <path d="M16 7L24 11.5V20.5L16 25L8 20.5V11.5L16 7Z" stroke="#F59E0B" strokeWidth="1.4" strokeOpacity="0.7" strokeLinejoin="round" />
            <circle cx="16" cy="16" r="3" fill="#F59E0B" />
          </svg>
        </div>
        <div className="brand-text-container">
          <div className="brand-title">
            VELTRIX <span className="brand-badge">v2.4</span>
          </div>
          <div className="brand-tagline">AI OPERATING SYSTEM</div>
        </div>
      </div>

      <nav className="sidebar-nav">
        {NAVIGATION_SECTIONS.map((section, sIdx) => (
          <div key={`sec-${sIdx}`}>
            <div className="nav-section-title">{section.title}</div>
            <div className="nav-items-group">
              {section.items.map(item => {
                const isActive = activeTab === item.id;
                const badge = getBadgeValue(item.showBadge);

                return (
                  <div
                    key={item.id}
                    className={`nav-item ${isActive ? 'active' : ''}`}
                    onClick={() => onSelectTab(item.id)}
                    title={item.label}
                  >
                    {isActive && (
                      <motion.span layoutId="nav-active-marker" className="nav-active-marker" transition={{ type: 'spring', stiffness: 520, damping: 38 }} />
                    )}
                    <span className="nav-icon">
                      {item.id === 'command' && (
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon>
                        </svg>
                      )}
                      {item.id === 'agents' && (
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <rect x="3" y="11" width="18" height="10" rx="2"></rect>
                          <circle cx="12" cy="5" r="2"></circle>
                          <path d="M12 7v4"></path>
                          <line x1="8" y1="16" x2="8" y2="16"></line>
                          <line x1="16" y1="16" x2="16" y2="16"></line>
                        </svg>
                      )}
                      {item.id === 'tasks' && (
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                          <polyline points="14 2 14 8 20 8"></polyline>
                          <line x1="16" y1="13" x2="8" y2="13"></line>
                          <line x1="16" y1="17" x2="8" y2="17"></line>
                          <polyline points="10 9 9 9 8 9"></polyline>
                        </svg>
                      )}
                      {item.id === 'memory' && (
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <circle cx="12" cy="12" r="9"></circle>
                          <path d="M12 3v18"></path>
                          <path d="M3 12h18"></path>
                        </svg>
                      )}
                      {item.id === 'council' && (
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <path d="M3 21h18"></path>
                          <path d="M5 21V10"></path>
                          <path d="M19 21V10"></path>
                          <path d="M9 21V10"></path>
                          <path d="M15 21V10"></path>
                          <path d="M2 10l10-7 10 7"></path>
                        </svg>
                      )}
                      {item.id === 'telemetry' && (
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                          <rect x="2" y="2" width="20" height="8" rx="2" ry="2"></rect>
                          <rect x="2" y="14" width="20" height="8" rx="2" ry="2"></rect>
                          <line x1="6" y1="6" x2="6.01" y2="6"></line>
                          <line x1="6" y1="18" x2="6.01" y2="18"></line>
                        </svg>
                      )}
                    </span>
                    <span className="nav-label">{item.label}</span>
                    {badge !== null && <span className="nav-badge">{badge}</span>}
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      {/* Operator Profile Card & Collapse Controller */}
      <div className="sidebar-footer">
        {!isCollapsed && (
          <div className="sidebar-scope" title="Live microphone / speech signal level">
            <span className="sidebar-scope-label">SIGNAL</span>
            <Oscilloscope level={audioLevel} height={42} />
          </div>
        )}
        <div className="operator-profile-card">
          <div className="operator-avatar">
            <span>M</span>
          </div>
          <div className="operator-info">
            <span className="operator-title">Operator</span>
            <span className="operator-status">
              <span className="operator-status-dot"></span> Online
            </span>
          </div>
        </div>

        <button 
          className="sidebar-collapse-btn"
          onClick={onToggleCollapse}
          title={isCollapsed ? "Expand Sidebar" : "Collapse Sidebar"}
        >
          <span>{isCollapsed ? '▶' : '◀'}</span>
          <span className="nav-label">{isCollapsed ? '' : 'Collapse Menu'}</span>
        </button>
      </div>
    </aside>
    </>
  );
}
