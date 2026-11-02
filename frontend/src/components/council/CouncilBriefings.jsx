import React, { useState, useEffect } from 'react';
import { api } from '../../services/api';
import { LiveIndicator } from '../common';

export function CouncilMeetings({ meetings = [] }) {
  return (
    <div className="council-content-card">
      <div className="council-section-header">
        <div className="council-header-title-group">
          <span className="council-header-title">🏛️ Weekly AI Council Sessions</span>
          <LiveIndicator label="COUNCIL READY" color="var(--brand-primary)" />
        </div>
        <span className="council-header-sub">Autonomous multi-agent deliberation and alignment</span>
      </div>

      {meetings.length === 0 ? (
        <div className="council-empty-state">
          <div className="classical-building-icon">
            <svg width="52" height="52" viewBox="0 0 52 52" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path d="M26 6L6 18H46L26 6Z" fill="#141B23" stroke="#F59E0B" strokeWidth="2" strokeLinejoin="round" />
              <line x1="12" y1="18" x2="12" y2="40" stroke="#F59E0B" strokeWidth="2" />
              <line x1="21" y1="18" x2="21" y2="40" stroke="#F59E0B" strokeWidth="2" />
              <line x1="31" y1="18" x2="31" y2="40" stroke="#F59E0B" strokeWidth="2" />
              <line x1="40" y1="18" x2="40" y2="40" stroke="#F59E0B" strokeWidth="2" />
              <path d="M4 40H48V46H4V40Z" fill="#141B23" stroke="#F59E0B" strokeWidth="2" strokeLinejoin="round" />
            </svg>
          </div>
          <h3 className="empty-state-title">Waiting for Next Autonomous Session</h3>
          <p className="empty-state-desc">
            The weekly AI Council convenes on schedule or can be convened autonomously to debate organization-wide initiatives, architectural proposals, and security alignment.
          </p>
          <div className="council-readiness-badge">
            <span className="readiness-dot" />
            <span>38 Specialist Voting Quorum Standby</span>
          </div>
        </div>
      ) : (
        <div className="meetings-list">
          {meetings.map((m, idx) => (
            <div key={idx} className="meeting-record-card">
              <div className="meeting-title-row">
                <strong className="meeting-title">{m.title || m.topic}</strong>
                <span className="meeting-date">{m.created_at || 'Archived Session'}</span>
              </div>
              <div className="meeting-summary">
                {m.summary || (m.transcript && m.transcript.slice(0, 200))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function ExecutiveBriefings({ reports = [] }) {
  return (
    <div className="council-content-card">
      <div className="council-section-header">
        <div className="council-header-title-group">
          <span className="council-header-title">📰 Executive Daily Briefings</span>
          <LiveIndicator label="INTELLIGENCE ACTIVE" color="var(--color-success)" />
        </div>
        <span className="council-header-sub">Synthesized intelligence compiled autonomously by Maya</span>
      </div>

      {reports.length === 0 ? (
        <div className="council-empty-state">
          <div className="classical-building-icon">
            <svg width="52" height="52" viewBox="0 0 52 52" fill="none" xmlns="http://www.w3.org/2000/svg">
              <rect x="10" y="8" width="32" height="38" rx="2" fill="#141B23" stroke="#F59E0B" strokeWidth="2" />
              <line x1="16" y1="16" x2="36" y2="16" stroke="#F59E0B" strokeWidth="2" strokeLinecap="round" />
              <line x1="16" y1="22" x2="30" y2="22" stroke="#F59E0B" strokeWidth="2" strokeLinecap="round" />
              <line x1="16" y1="28" x2="34" y2="28" stroke="#F59E0B" strokeWidth="2" strokeLinecap="round" />
            </svg>
          </div>
          <h3 className="empty-state-title">Executive Briefing Engine Standby</h3>
          <p className="empty-state-desc">
            Maya compiles periodic organizational executive briefings summarizing specialist accomplishments, tool execution metrics, and continuous memory indexing.
          </p>
          <div className="council-readiness-badge">
            <span className="readiness-dot" />
            <span>Continuous Telemetry Ingestion Active</span>
          </div>
        </div>
      ) : (
        <div className="reports-list">
          {reports.map((r, idx) => (
            <div key={idx} className="meeting-record-card">
              <div className="meeting-title-row">
                <strong className="meeting-title">{r.title}</strong>
                <span className="meeting-date">{r.created_at || 'Daily Synthesis'}</span>
              </div>
              <pre className="report-pre-content">{r.content}</pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function CouncilBriefings() {
  const [meetings, setMeetings] = useState([]);
  const [reports, setReports] = useState([]);

  useEffect(() => {
    api.getMeetings()
      .then(data => { if (Array.isArray(data)) setMeetings(data); })
      .catch(err => console.warn('[Council] Meetings fetch notice:', err));

    api.getReports()
      .then(data => { if (Array.isArray(data)) setReports(data); })
      .catch(err => console.warn('[Council] Reports fetch notice:', err));
  }, []);

  return (
    <div className="council-page-container">
      {/* Page Header */}
      <div className="council-header-row">
        <div>
          <h1 className="section-main-title">VELTRIX Autonomous Council & Briefings</h1>
          <p className="section-main-desc">
            Executive leadership deliberative sessions and automated intelligence reports synthesized by Maya.
          </p>
        </div>
      </div>

      {/* Dual-Panel Composition (Fills Full Viewport Width) */}
      <div className="council-dual-grid">
        <CouncilMeetings meetings={meetings} />
        <ExecutiveBriefings reports={reports} />
      </div>
    </div>
  );
}
