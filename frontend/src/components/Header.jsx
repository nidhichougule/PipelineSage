import React from 'react';

export default function Header({ title, repoConfig, dataMode, onToggleDataMode, backendOnline }) {
  const repoLabel = repoConfig ? `${repoConfig.owner}/${repoConfig.repo}` : 'nidhichougule/PipelineSage-demo';

  return (
    <header className="header">
      <div className="header-title">
        <h2>{title}</h2>
      </div>
      <div className="header-meta">
        <button
          type="button"
          className={`badge-pill ${dataMode === 'live' ? 'live' : 'demo'}`}
          onClick={onToggleDataMode}
          title="Switch between Live Backend API and Demo Data Preview"
          style={{ cursor: 'pointer' }}
        >
          {dataMode === 'live' ? 'LIVE API MODE' : 'DEMO DATA PREVIEW'}
        </button>
        <div className="repo-pill">
          <span
            className="status-dot"
            style={{
              backgroundColor: backendOnline ? 'var(--accent-green)' : 'var(--accent-amber)',
              boxShadow: backendOnline
                ? '0 0 8px rgba(16, 185, 129, 0.6)'
                : '0 0 8px rgba(245, 158, 11, 0.6)',
            }}
          ></span>
          <span>{repoLabel}</span>
        </div>
        <span>{backendOnline ? 'Backend Online' : 'Backend Unreachable'}</span>
      </div>
    </header>
  );
}
