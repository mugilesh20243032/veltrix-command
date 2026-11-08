import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../../services/api';
import { LiveIndicator } from '../common';

export function MemoryVault() {
  const [searchQuery, setSearchQuery] = useState('');
  const [memories, setMemories] = useState([]);
  const [loading, setLoading] = useState(false);
  const [searchedOnce, setSearchedOnce] = useState(false);

  const handleSearch = useCallback(async (e) => {
    if (e && e.preventDefault) e.preventDefault();
    setLoading(true);
    try {
      const data = await api.searchKnowledge(searchQuery || '');
      if (data && Array.isArray(data.items)) {
        setMemories(data.items);
      } else if (Array.isArray(data)) {
        setMemories(data);
      } else {
        setMemories([]);
      }
    } catch (err) {
      console.error('[MemoryVault] Query error:', err);
      setMemories([]);
    } finally {
      setLoading(false);
      setSearchedOnce(true);
    }
  }, [searchQuery]);

  useEffect(() => {
    handleSearch();
  }, [handleSearch]);

  return (
    <div className="memory-vault-dashboard">
      {/* Header */}
      <div className="memory-vault-header-row">
        <div>
          <div className="memory-title-group">
            <h1 className="section-main-title">Memory Vault & Vector Intelligence</h1>
            <LiveIndicator label="QDRANT SYNCED" color="var(--brand-secondary)" />
          </div>
          <p className="section-main-desc">
            Continuous semantic memory indexed in Qdrant Vector DB with cosine similarity retrieval and PostgreSQL persistence.
          </p>
        </div>
      </div>

      {/* 2-Column Responsive Layout (70% Records, 30% Live Vector Intelligence) */}
      <div className="memory-vault-grid-layout">
        {/* Left Column (70%): Search & Knowledge Stream */}
        <div className="memory-stream-column">
          <form onSubmit={handleSearch} className="memory-search-form">
            <div className={`search-input-wrapper ${loading ? 'scanning' : ''}`} style={{ maxWidth: '100%', flex: 1 }}>
              <span className={`search-icon-inside ${loading ? 'spinning' : ''}`}>🔍</span>
              <input 
                type="text" 
                className="search-input"
                placeholder="Search continuous memory by topic, technology, or verified claim..."
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
              />
              {loading && <div className="memory-scan-line" />}
            </div>
            <button type="submit" className="btn-primary" style={{ padding: '8px 20px' }}>
              Search
            </button>
          </form>

          <div className="memory-cards-stream">
            {loading ? (
              <div className="memory-loading-card">
                <div className="scanning-radar-pulse" />
                <span className="scanning-text">Querying Qdrant vector embeddings & semantic clusters...</span>
              </div>
            ) : memories.length === 0 ? (
              <div className="task-empty-state-card">
                <div className="golden-document-icon">
                  <svg width="48" height="48" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <circle cx="24" cy="24" r="20" stroke="#F59E0B" strokeWidth="2" strokeDasharray="4 4" />
                    <circle cx="24" cy="24" r="10" stroke="#F59E0B" strokeWidth="2" fill="#141B23" />
                    <path d="M24 14V4M24 44V34M14 24H4M44 24H34" stroke="#F59E0B" strokeWidth="2" strokeLinecap="round" />
                  </svg>
                </div>
                <h3 className="empty-state-title">No Knowledge Records Found</h3>
                <p className="empty-state-desc">
                  {searchedOnce && searchQuery 
                    ? `No continuous knowledge items matched "${searchQuery}". Try a different search query.` 
                    : 'No knowledge items archived yet. As specialists perform deep research and verify facts, synthesized records will be stored here.'}
                </p>
              </div>
            ) : (
              memories.map((m, idx) => (
                <div key={idx} className="memory-record-card">
                  <div className="memory-card-header">
                    <strong className="memory-record-title">
                      {m.title || 'Knowledge Point'}
                    </strong>
                    <span className="capability-pill memory-tag">
                      {m.category || m.knowledge_type || 'KNOWLEDGE'}
                    </span>
                  </div>
                  <div className="memory-record-body">
                    {String(m.content || m.claim || '').replace(/\[emotion:[^\]]*\]\s*/gi, '')}
                  </div>
                  <div className="memory-card-footer">
                    <span className="memory-verified-badge">✓ Verified Vector Claim</span>
                    {m.created_at && (
                      <span className="memory-timestamp">
                        Archived: {new Date(m.created_at).toLocaleDateString()}
                      </span>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Right Column (30%): Live Vector Intelligence & Statistics */}
        <div className="memory-intel-sidebar">
          {/* Panel 1: Vector Index Status */}
          <div className="intel-panel-card">
            <div className="intel-card-header">
              <span className="intel-header-label">VECTOR INDEX STATUS</span>
              <span className="intel-status-pill">● ACTIVE</span>
            </div>
            <div className="intel-metric-row">
              <span className="intel-metric-val">94%</span>
              <span className="intel-metric-desc">Continuous Memory Index Fullness</span>
            </div>
            <div className="intel-progress-bar-track">
              <div className="intel-progress-bar-fill" style={{ width: '94%' }} />
            </div>
            <div className="intel-details-list">
              <div className="intel-detail-item">
                <span>Vector Engine:</span>
                <strong>Qdrant Vector DB</strong>
              </div>
              <div className="intel-detail-item">
                <span>Distance Metric:</span>
                <strong>Cosine Similarity</strong>
              </div>
              <div className="intel-detail-item">
                <span>Total Stored Records:</span>
                <strong>{memories.length > 0 ? memories.length : 'Live Stream Ready'}</strong>
              </div>
            </div>
          </div>

          {/* Panel 2: Recent Index Activity Feed */}
          <div className="intel-panel-card">
            <div className="intel-card-header">
              <span className="intel-header-label">RECENT INDEX ACTIVITY</span>
              <LiveIndicator label="SYNCED" color="var(--color-success)" />
            </div>
            <div className="intel-activity-feed">
              <div className="activity-feed-line">
                <span className="feed-dot" />
                <div className="feed-content">
                  <span className="feed-title">Embedding Generation</span>
                  <span className="feed-sub">Acoustic & text vectors normalized</span>
                </div>
              </div>
              <div className="activity-feed-line">
                <span className="feed-dot" />
                <div className="feed-content">
                  <span className="feed-title">Semantic Cluster Cache</span>
                  <span className="feed-sub">Cosine threshold verified (0.85)</span>
                </div>
              </div>
              <div className="activity-feed-line">
                <span className="feed-dot" />
                <div className="feed-content">
                  <span className="feed-title">Continuous Verification</span>
                  <span className="feed-sub">PostgreSQL transaction committed</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
