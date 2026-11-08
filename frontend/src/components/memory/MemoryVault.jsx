import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../../services/api';
import { LiveIndicator } from '../common';
import { useInsights } from '../../hooks/useInsights';

export function MemoryVault() {
  const { data: stats, error: statsError } = useInsights(api.getMemoryStats, 15000);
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
            <LiveIndicator
              label={stats ? (stats.vector.reachable ? 'QDRANT ONLINE' : 'QDRANT OFFLINE') : 'CHECKING…'}
              color={stats && !stats.vector.reachable ? 'var(--cp-red)' : 'var(--brand-secondary)'}
              active={Boolean(stats && stats.vector.reachable)}
            />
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
          {/* Panel 1: Vector Index Status (live values from /api/insights/memory) */}
          <div className="intel-panel-card">
            <div className="intel-card-header">
              <span className="intel-header-label">VECTOR INDEX STATUS</span>
              <span className="intel-status-pill">
                {statsError && !stats ? '● UNAVAILABLE' : stats?.vector?.reachable ? '● ONLINE' : stats ? '● OFFLINE' : '● …'}
              </span>
            </div>
            <div className="intel-metric-row">
              <span className="intel-metric-val">{stats ? `${stats.index_percent}%` : '—'}</span>
              <span className="intel-metric-desc">of stored memories are vector-indexed</span>
            </div>
            <div className="intel-progress-bar-track">
              <div className="intel-progress-bar-fill" style={{ width: `${stats ? stats.index_percent : 0}%` }} />
            </div>
            <div className="intel-details-list">
              <div className="intel-detail-item">
                <span>Vector Engine:</span>
                <strong>{stats?.vector?.engine || '—'}{stats ? (stats.vector.reachable ? '' : ' (unreachable)') : ''}</strong>
              </div>
              <div className="intel-detail-item">
                <span>Embedding Model:</span>
                <strong>{stats ? (stats.vector.embeddings.available ? stats.vector.embeddings.name : 'None — recency fallback') : '—'}</strong>
              </div>
              <div className="intel-detail-item">
                <span>Distance Metric:</span>
                <strong>{stats?.vector?.metric ? stats.vector.metric[0].toUpperCase() + stats.vector.metric.slice(1) : '—'}</strong>
              </div>
              <div className="intel-detail-item">
                <span>Indexed / Stored:</span>
                <strong>{stats ? `${stats.indexed} / ${stats.total}` : '—'}</strong>
              </div>
              <div className="intel-detail-item">
                <span>Vectors in Store:</span>
                <strong>{stats?.vector?.points ?? '—'}</strong>
              </div>
              <div className="intel-detail-item">
                <span>Knowledge Items:</span>
                <strong>{stats ? stats.knowledge_items : '—'}</strong>
              </div>
            </div>
          </div>

          {/* Panel 2: most recent memory writes */}
          <div className="intel-panel-card">
            <div className="intel-card-header">
              <span className="intel-header-label">RECENT MEMORY WRITES</span>
              <LiveIndicator label="LIVE" color="var(--color-success)" active={Boolean(stats)} />
            </div>
            <div className="intel-activity-feed">
              {(stats?.recent || []).length === 0 && (
                <div className="activity-feed-line">
                  <span className="feed-dot" />
                  <div className="feed-content">
                    <span className="feed-title">{stats ? 'No memories stored yet' : 'Waiting for the backend…'}</span>
                  </div>
                </div>
              )}
              {(stats?.recent || []).map((m, i) => (
                <div className="activity-feed-line" key={`${m.created_at}-${i}`}>
                  <span className="feed-dot" style={m.indexed ? undefined : { background: 'var(--cp-yellow)' }} />
                  <div className="feed-content">
                    <span className="feed-title">{m.agent_key.toUpperCase()} · {m.indexed ? 'indexed' : 'not indexed'}</span>
                    <span className="feed-sub">{String(m.snippet).replace(/\[emotion:[^\]]*\]\s*/gi, '')}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
