import React, { useState } from 'react';
import StatusNotice from '../components/StatusNotice';
import { fetchRepository, getApiBaseUrl } from '../services/api';

export default function Settings({ repoConfig, onUpdateRepoConfig, backendOnline, onRefreshHealth }) {
  const [owner, setOwner] = useState(repoConfig.owner);
  const [repo, setRepo] = useState(repoConfig.repo);
  const [checking, setChecking] = useState(false);
  const [repoResult, setRepoResult] = useState(null);
  const [repoError, setRepoError] = useState(null);

  const apiBaseUrl = getApiBaseUrl();

  const handleSaveAndVerify = async (e) => {
    e.preventDefault();
    const nextConfig = {
      owner: owner.trim() || 'nidhichougule',
      repo: repo.trim() || 'PipelineSage-demo',
    };
    onUpdateRepoConfig(nextConfig);
    setChecking(true);
    setRepoError(null);
    setRepoResult(null);
    try {
      await onRefreshHealth();
      const summary = await fetchRepository(nextConfig);
      setRepoResult(summary);
    } catch (err) {
      setRepoError(err);
    } finally {
      setChecking(false);
    }
  };

  return (
    <div className="panel" style={{ maxWidth: '760px' }}>
      <div className="panel-header">
        <span className="panel-title">Repository & Backend Connection Settings</span>
      </div>
      <form
        onSubmit={handleSaveAndVerify}
        style={{ padding: '24px', display: 'flex', flexDirection: 'column', gap: '18px' }}
      >
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '14px' }}>
          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '6px' }}>
              GitHub Owner
            </label>
            <input
              type="text"
              value={owner}
              onChange={(e) => setOwner(e.target.value)}
              style={{
                width: '100%',
                padding: '10px 12px',
                backgroundColor: 'var(--bg-tertiary)',
                border: '1px solid var(--border-color)',
                color: 'var(--text-primary)',
                borderRadius: '6px',
                fontFamily: 'var(--font-mono)',
                fontSize: '0.85rem',
              }}
            />
          </div>
          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '6px' }}>
              GitHub Repository
            </label>
            <input
              type="text"
              value={repo}
              onChange={(e) => setRepo(e.target.value)}
              style={{
                width: '100%',
                padding: '10px 12px',
                backgroundColor: 'var(--bg-tertiary)',
                border: '1px solid var(--border-color)',
                color: 'var(--text-primary)',
                borderRadius: '6px',
                fontFamily: 'var(--font-mono)',
                fontSize: '0.85rem',
              }}
            />
          </div>
        </div>

        <div>
          <label style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '6px' }}>
            FastAPI Backend Base URL (via VITE_API_BASE_URL)
          </label>
          <input
            type="text"
            readOnly
            value={apiBaseUrl}
            style={{
              width: '100%',
              padding: '10px 12px',
              backgroundColor: 'var(--bg-tertiary)',
              border: '1px solid var(--border-color)',
              color: 'var(--text-primary)',
              borderRadius: '6px',
              fontFamily: 'var(--font-mono)',
              fontSize: '0.85rem',
            }}
          />
        </div>

        <div>
          <label style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '6px' }}>
            Security & Token Policy
          </label>
          <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
            No GitHub tokens or database credentials are shipped to or stored in the browser. All GitHub
            authentication stays strictly inside backend <code>backend/.env</code>.
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <button type="submit" className="btn-action active" disabled={checking}>
            {checking ? 'Verifying...' : 'Save Repository & Test Connection'}
          </button>
          <span style={{ fontSize: '0.82rem', color: backendOnline ? 'var(--accent-green)' : 'var(--accent-amber)' }}>
            {backendOnline ? 'Backend /health reachable' : 'Backend /health unreachable'}
          </span>
        </div>

        {repoResult && (
          <StatusNotice
            variant="info"
            title={`Connected to ${repoResult.full_name}`}
            message={`Default branch: ${repoResult.default_branch} | Visibility: ${repoResult.private ? 'Private' : 'Public'}`}
          />
        )}

        {repoError && (
          <StatusNotice
            variant={repoError.kind === 'auth' ? 'warning' : 'error'}
            title={`Repository Verification Failed${repoError.status ? ` (HTTP ${repoError.status})` : ''}`}
            message={repoError.message}
          />
        )}
      </form>
    </div>
  );
}
