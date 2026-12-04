import React, { useEffect, useState } from 'react';
import StatusNotice from '../components/StatusNotice';
import { MOCK_WORKFLOW_RUNS } from '../data/mockData';
import { fetchWorkflowRuns } from '../services/api';

function badgeClass(conclusion, status) {
  if (conclusion === 'success') return 'success';
  if (conclusion === 'failure' || conclusion === 'timed_out') return 'failure';
  if (status === 'in_progress' || status === 'queued' || conclusion === 'cancelled') return 'warning';
  return 'warning';
}

export default function WorkflowRuns({ repoConfig, dataMode, onSwitchToDemo, onSelectRun }) {
  const [filter, setFilter] = useState('all');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [runsData, setRunsData] = useState(null);

  const perPage = 15;

  useEffect(() => {
    setPage(1);
  }, [filter, repoConfig.owner, repoConfig.repo, dataMode]);

  useEffect(() => {
    if (dataMode !== 'live') return;

    let cancelled = false;
    setLoading(true);
    setError(null);

    fetchWorkflowRuns({
      ...repoConfig,
      status: filter === 'all' ? undefined : filter,
      page,
      perPage,
    })
      .then((payload) => {
        if (!cancelled) setRunsData(payload);
      })
      .catch((err) => {
        if (!cancelled) setError(err);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [dataMode, repoConfig.owner, repoConfig.repo, filter, page]);

  if (dataMode === 'demo') {
    const filteredMock = MOCK_WORKFLOW_RUNS.filter((run) =>
      filter === 'all' ? true : run.status === filter
    );
    return (
      <div className="panel">
        <div className="panel-header">
          <div>
            <span className="panel-title">Workflow Execution History</span>
            <span className="badge-pill demo" style={{ marginLeft: '12px' }}>
              DEMO DATA PREVIEW
            </span>
          </div>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button className={`btn-action ${filter === 'all' ? 'active' : ''}`} onClick={() => setFilter('all')}>
              All Runs
            </button>
            <button className={`btn-action ${filter === 'failure' ? 'active' : ''}`} onClick={() => setFilter('failure')}>
              Failures Only
            </button>
            <button className={`btn-action ${filter === 'success' ? 'active' : ''}`} onClick={() => setFilter('success')}>
              Successes Only
            </button>
          </div>
        </div>
        <div className="table-wrapper">
          <table>
            <thead>
              <tr>
                <th>Run ID</th>
                <th>Workflow Name</th>
                <th>Branch</th>
                <th>Commit</th>
                <th>Author</th>
                <th>Status</th>
                <th>Duration</th>
                <th>Execution Time</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {filteredMock.map((run) => (
                <tr key={run.id}>
                  <td style={{ fontFamily: 'var(--font-mono)' }}>#{run.id}</td>
                  <td>{run.workflow}</td>
                  <td style={{ fontFamily: 'var(--font-mono)' }}>{run.branch}</td>
                  <td style={{ fontFamily: 'var(--font-mono)' }}>{run.commit}</td>
                  <td>{run.author}</td>
                  <td>
                    <span className={`status-badge ${run.status}`}>{run.status}</span>
                  </td>
                  <td>{run.duration}</td>
                  <td style={{ color: 'var(--text-muted)' }}>{run.timestamp}</td>
                  <td>
                    {run.status === 'failure' ? (
                      <button className="btn-action" onClick={() => onSelectRun(run.id)}>
                        View Demo Diagnosis
                      </button>
                    ) : (
                      <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>Clean</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  const runs = runsData?.runs || [];
  const totalCount = runsData?.total_count || 0;
  const hasNext = page * perPage < totalCount;

  return (
    <div>
      {error && (
        <StatusNotice
          variant={error.kind === 'auth' || error.kind === 'rate_limit' ? 'warning' : 'error'}
          title={`Failed to load workflow runs${error.status ? ` (HTTP ${error.status})` : ''}`}
          message={error.message}
          actionLabel="Switch to Demo Preview"
          onAction={onSwitchToDemo}
        />
      )}

      <div className="panel">
        <div className="panel-header">
          <div>
            <span className="panel-title">Workflow Execution History</span>
            <span className="badge-pill live" style={{ marginLeft: '12px' }}>
              LIVE API ({totalCount} total)
            </span>
          </div>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button className={`btn-action ${filter === 'all' ? 'active' : ''}`} onClick={() => setFilter('all')}>
              All Runs
            </button>
            <button className={`btn-action ${filter === 'failure' ? 'active' : ''}`} onClick={() => setFilter('failure')}>
              Failures Only
            </button>
            <button className={`btn-action ${filter === 'success' ? 'active' : ''}`} onClick={() => setFilter('success')}>
              Successes Only
            </button>
          </div>
        </div>

        {loading && (
          <div style={{ padding: '20px', color: 'var(--text-secondary)', fontSize: '0.85rem' }}>
            Loading workflow runs for {repoConfig.owner}/{repoConfig.repo}...
          </div>
        )}

        {!loading && !error && runs.length === 0 && (
          <div style={{ padding: '24px', color: 'var(--text-secondary)', fontSize: '0.85rem' }}>
            No workflow runs matched filter "{filter}" for {repoConfig.owner}/{repoConfig.repo}.
          </div>
        )}

        {!loading && runs.length > 0 && (
          <>
            <div className="table-wrapper">
              <table>
                <thead>
                  <tr>
                    <th>Run ID</th>
                    <th>Workflow Name</th>
                    <th>Branch</th>
                    <th>Commit SHA</th>
                    <th>Event</th>
                    <th>Conclusion</th>
                    <th>Created</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run) => (
                    <tr key={run.id}>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>#{run.id}</td>
                      <td>{run.name}</td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>{run.head_branch || '—'}</td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>{run.head_sha ? run.head_sha.slice(0, 7) : '—'}</td>
                      <td style={{ color: 'var(--text-secondary)' }}>{run.event}</td>
                      <td>
                        <span className={`status-badge ${badgeClass(run.conclusion, run.status)}`}>
                          {run.conclusion || run.status}
                        </span>
                      </td>
                      <td style={{ color: 'var(--text-muted)' }}>
                        {run.created_at ? new Date(run.created_at).toLocaleString() : '—'}
                      </td>
                      <td>
                        <button className="btn-action" onClick={() => onSelectRun(run.id)}>
                          Inspect Job & Diagnosis
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div
              style={{
                padding: '12px 16px',
                borderTop: '1px solid var(--border-color)',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                fontSize: '0.8rem',
                color: 'var(--text-secondary)',
              }}
            >
              <span>Page {page}</span>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button className="btn-action" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
                  Previous
                </button>
                <button className="btn-action" disabled={!hasNext} onClick={() => setPage((p) => p + 1)}>
                  Next
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
