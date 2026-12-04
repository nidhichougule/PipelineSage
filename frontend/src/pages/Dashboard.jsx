import React, { useEffect, useState } from 'react';
import StatCard from '../components/StatCard';
import StatusNotice from '../components/StatusNotice';
import { MOCK_METRICS, MOCK_WORKFLOW_RUNS } from '../data/mockData';
import { fetchRepository, fetchWorkflowRuns } from '../services/api';

function badgeClassForConclusion(conclusion, status) {
  if (conclusion === 'success') return 'success';
  if (conclusion === 'failure' || conclusion === 'timed_out') return 'failure';
  if (status === 'in_progress' || status === 'queued' || conclusion === 'cancelled') return 'warning';
  return 'warning';
}

function formatDuration(createdAt, updatedAt) {
  if (!createdAt || !updatedAt) return '—';
  const secs = Math.max(0, Math.round((new Date(updatedAt) - new Date(createdAt)) / 1000));
  if (secs < 60) return `${secs}s`;
  const mins = Math.floor(secs / 60);
  const rem = secs % 60;
  return `${mins}m ${rem}s`;
}

export default function Dashboard({ repoConfig, dataMode, onSwitchToDemo, onSelectRun }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [repoInfo, setRepoInfo] = useState(null);
  const [runsData, setRunsData] = useState(null);

  useEffect(() => {
    if (dataMode !== 'live') return;

    let cancelled = false;
    setLoading(true);
    setError(null);

    Promise.all([
      fetchRepository(repoConfig),
      fetchWorkflowRuns({ ...repoConfig, page: 1, perPage: 15 }),
    ])
      .then(([repoPayload, runsPayload]) => {
        if (cancelled) return;
        setRepoInfo(repoPayload);
        setRunsData(runsPayload);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [dataMode, repoConfig.owner, repoConfig.repo]);

  if (dataMode === 'demo') {
    return (
      <div>
        <StatusNotice
          variant="demo"
          title="Demo Data Preview"
          message="Displaying static Phase 2 sample metrics and demo runs. Switch to Live API Mode in the header to query the FastAPI backend."
        />
        <div className="stats-grid">
          <StatCard title="Total Workflow Runs" value={MOCK_METRICS.totalRuns} subtext="Demo fixture count" />
          <StatCard title="Pipeline Failure Rate" value={MOCK_METRICS.failureRate} subtext="Demo sample metric" />
          <StatCard title="Diagnosed Failures" value={MOCK_METRICS.diagnosedFailures} subtext="Demo sample count" />
          <StatCard title="Avg Triage Latency" value={MOCK_METRICS.avgTriageTime} subtext="Demo placeholder" />
        </div>

        <div className="panel">
          <div className="panel-header">
            <span className="panel-title">Recent Workflow Executions</span>
            <span className="badge-pill demo">DEMO DATA PREVIEW</span>
          </div>
          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Run ID</th>
                  <th>Workflow</th>
                  <th>Branch</th>
                  <th>Commit</th>
                  <th>Status</th>
                  <th>Duration</th>
                  <th>Failure Category</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {MOCK_WORKFLOW_RUNS.map((run) => (
                  <tr key={run.id}>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>#{run.id}</td>
                    <td>{run.workflow}</td>
                    <td style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-secondary)' }}>{run.branch}</td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>{run.commit}</td>
                    <td>
                      <span className={`status-badge ${run.status}`}>{run.status}</span>
                    </td>
                    <td>{run.duration}</td>
                    <td>
                      {run.category === 'None' ? (
                        <span style={{ color: 'var(--text-muted)' }}>—</span>
                      ) : (
                        <span className="status-badge warning">{run.category}</span>
                      )}
                    </td>
                    <td>
                      {run.status === 'failure' ? (
                        <button className="btn-action" onClick={() => onSelectRun(run.id)}>
                          Inspect Demo Diagnosis
                        </button>
                      ) : (
                        <button className="btn-action" disabled style={{ opacity: 0.5 }}>
                          Healthy
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    );
  }

  const runs = runsData?.runs || [];
  const failedInPage = runs.filter((r) => r.conclusion === 'failure' || r.conclusion === 'timed_out').length;
  const completedInPage = runs.filter((r) => r.conclusion !== null).length;
  const failureRate = completedInPage > 0 ? `${((failedInPage / completedInPage) * 100).toFixed(1)}%` : '—';
  const rateLimit = runsData?.rate_limit;

  return (
    <div>
      {loading && (
        <StatusNotice
          variant="info"
          title="Loading repository and workflow runs..."
          message={`Fetching GitHub Actions metadata for ${repoConfig.owner}/${repoConfig.repo} via FastAPI.`}
        />
      )}

      {error && (
        <StatusNotice
          variant={error.kind === 'auth' || error.kind === 'rate_limit' ? 'warning' : 'error'}
          title={`Backend API Error${error.status ? ` (HTTP ${error.status})` : ''}`}
          message={error.message}
          actionLabel="View Demo Preview"
          onAction={onSwitchToDemo}
        />
      )}

      <div className="stats-grid">
        <StatCard
          title="Total Workflow Runs"
          value={runsData ? runsData.total_count : '—'}
          subtext={repoInfo ? `${repoInfo.full_name} (${repoInfo.default_branch})` : 'Live repository total'}
        />
        <StatCard
          title="Observed Failure Rate"
          value={failureRate}
          subtext={`Across ${completedInPage} completed run(s) in latest page`}
        />
        <StatCard
          title="Failed Runs (Page)"
          value={runsData ? failedInPage : '—'}
          subtext={`Showing ${runs.length} recent run(s)`}
        />
        <StatCard
          title="GitHub API Quota"
          value={rateLimit ? `${rateLimit.remaining}/${rateLimit.limit}` : '—'}
          subtext="Remaining requests from backend"
        />
      </div>

      <div className="panel">
        <div className="panel-header">
          <span className="panel-title">Recent Workflow Executions</span>
          <span className="badge-pill live">LIVE GITHUB METADATA</span>
        </div>

        {!loading && !error && runs.length === 0 ? (
          <div style={{ padding: '24px', color: 'var(--text-secondary)', fontSize: '0.85rem' }}>
            No workflow runs were returned for {repoConfig.owner}/{repoConfig.repo}.
          </div>
        ) : (
          <div className="table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Run ID</th>
                  <th>Workflow</th>
                  <th>Branch</th>
                  <th>Commit SHA</th>
                  <th>Conclusion</th>
                  <th>Duration</th>
                  <th>Event</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run) => {
                  const outcome = run.conclusion || run.status;
                  return (
                    <tr key={run.id}>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>#{run.id}</td>
                      <td>{run.name}</td>
                      <td style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-secondary)' }}>
                        {run.head_branch || '—'}
                      </td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>
                        {run.head_sha ? run.head_sha.slice(0, 7) : '—'}
                      </td>
                      <td>
                        <span className={`status-badge ${badgeClassForConclusion(run.conclusion, run.status)}`}>
                          {outcome}
                        </span>
                      </td>
                      <td>{formatDuration(run.created_at, run.updated_at)}</td>
                      <td style={{ color: 'var(--text-secondary)' }}>{run.event}</td>
                      <td>
                        <button className="btn-action" onClick={() => onSelectRun(run.id)}>
                          Inspect Run
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
