import React, { useEffect, useState } from 'react';
import StatusNotice from '../components/StatusNotice';
import { MOCK_ACTIVE_DIAGNOSIS } from '../data/mockData';
import {
  classifyFailure,
  fetchRunJobs,
  fetchWorkflowRun,
  parseJobLogs,
  parseRawLogs,
} from '../services/api';

function stepBadge(conclusion) {
  if (conclusion === 'success') return 'success';
  if (conclusion === 'failure' || conclusion === 'timed_out') return 'failure';
  return 'warning';
}

export default function Diagnosis({ runId, repoConfig, dataMode, onSwitchToDemo, onBack }) {
  const [loadingRun, setLoadingRun] = useState(false);
  const [runError, setRunError] = useState(null);
  const [runDetails, setRunDetails] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [selectedJobId, setSelectedJobId] = useState(null);

  const [loadingJobAnalysis, setLoadingJobAnalysis] = useState(false);
  const [logsError, setLogsError] = useState(null);
  const [parsedError, setParsedError] = useState(null);
  const [classification, setClassification] = useState(null);

  // Stateless raw log triage fallback when live job logs cannot be retrieved
  const [manualLogText, setManualLogText] = useState('');
  const [manualStepHint, setManualStepHint] = useState('');
  const [manualLoading, setManualLoading] = useState(false);
  const [manualError, setManualError] = useState(null);

  useEffect(() => {
    if (dataMode !== 'live' || !runId) {
      setRunDetails(null);
      setJobs([]);
      setSelectedJobId(null);
      setParsedError(null);
      setClassification(null);
      setLogsError(null);
      return;
    }

    let cancelled = false;
    setLoadingRun(true);
    setRunError(null);

    Promise.all([fetchWorkflowRun(runId, repoConfig), fetchRunJobs(runId, repoConfig)])
      .then(([runPayload, jobsPayload]) => {
        if (cancelled) return;
        setRunDetails(runPayload);
        const list = jobsPayload?.jobs || [];
        setJobs(list);
        const preferred = list.find((j) => j.conclusion === 'failure' || j.conclusion === 'timed_out') || list[0];
        setSelectedJobId(preferred ? preferred.id : null);
      })
      .catch((err) => {
        if (!cancelled) setRunError(err);
      })
      .finally(() => {
        if (!cancelled) setLoadingRun(false);
      });

    return () => {
      cancelled = true;
    };
  }, [dataMode, runId, repoConfig.owner, repoConfig.repo]);

  const selectedJob = jobs.find((j) => j.id === selectedJobId) || null;

  useEffect(() => {
    if (dataMode !== 'live' || !selectedJob) return;

    let cancelled = false;
    setLoadingJobAnalysis(true);
    setLogsError(null);
    setParsedError(null);
    setClassification(null);

    const stepHint =
      selectedJob.failed_steps && selectedJob.failed_steps.length > 0
        ? selectedJob.failed_steps[0]
        : null;

    parseJobLogs(selectedJob.id, repoConfig)
      .then(async (parsed) => {
        if (cancelled) return;
        const enrichedParsed = {
          ...parsed,
          failed_step: parsed.failed_step || stepHint,
        };
        setParsedError(enrichedParsed);
        const cls = await classifyFailure({
          parsedError: enrichedParsed,
          failedStepHint: stepHint,
          jobConclusion: selectedJob.conclusion,
        });
        if (!cancelled) setClassification(cls);
      })
      .catch(async (err) => {
        if (cancelled) return;
        setLogsError(err);
        // Provide a transparent metadata-only classification fallback when logs cannot be downloaded
        try {
          const fallbackCls = await classifyFailure({
            failedStepHint: stepHint,
            jobConclusion: selectedJob.conclusion,
          });
          if (!cancelled) setClassification(fallbackCls);
        } catch {
          // Ignore fallback errors; logsError banner already informs the user
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingJobAnalysis(false);
      });

    return () => {
      cancelled = true;
    };
  }, [dataMode, selectedJobId, repoConfig.owner, repoConfig.repo]);

  const handleManualAnalyze = async (e) => {
    e.preventDefault();
    if (!manualLogText.trim()) return;
    setManualLoading(true);
    setManualError(null);
    try {
      const parsed = await parseRawLogs(manualLogText, manualStepHint.trim() || null);
      const cls = await classifyFailure({
        parsedError: parsed,
        rawLogs: manualLogText,
        failedStepHint: manualStepHint.trim() || null,
        jobConclusion: parsed.has_error ? 'failure' : 'success',
      });
      setParsedError(parsed);
      setClassification(cls);
      setLogsError(null);
    } catch (err) {
      setManualError(err);
    } finally {
      setManualLoading(false);
    }
  };

  if (dataMode === 'demo') {
    const diagnosis = MOCK_ACTIVE_DIAGNOSIS;
    return (
      <div className="diagnosis-container">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          {onBack ? (
            <button className="btn-action" onClick={onBack}>
              ← Back to Workflow Runs
            </button>
          ) : (
            <div />
          )}
          <span className="badge-pill demo">DEMO DIAGNOSIS PREVIEW</span>
        </div>

        <StatusNotice
          variant="demo"
          title="Demo Diagnosis Preview"
          message="This view uses static Phase 2 sample data (not live GitHub logs or database persistence)."
        />

        <div className="alert-banner">
          <div>
            <div className="alert-title">Demo Sample Cause: {diagnosis.topSuspectedCause}</div>
            <div className="alert-subtitle">
              Category: <strong>{diagnosis.detectedCategory}</strong> | Failing Stage:{' '}
              <strong>{diagnosis.failingStep}</strong>
            </div>
          </div>
          <div style={{ textAlign: 'right' }}>
            <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Demo Heuristic Score</span>
            <div style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--accent-purple)' }}>
              {(diagnosis.confidenceScore * 100).toFixed(0)}%
            </div>
          </div>
        </div>

        <div className="diagnosis-grid">
          <div>
            <div className="panel">
              <div className="panel-header">
                <span className="panel-title">Sample Error Traceback (Demo)</span>
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                  Demo Run #{diagnosis.runId}
                </span>
              </div>
              <div style={{ padding: '16px' }}>
                <div className="log-viewer">
                  {diagnosis.rawLogExcerpt.map((line, idx) => (
                    <span
                      key={idx}
                      className={`log-line ${line.includes('ERROR') || line.includes('ModuleNotFoundError') ? 'error' : ''}`}
                    >
                      {line}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>
          <div>
            <div className="evidence-box">
              <div className="evidence-title">Demo Evidence Summary</div>
              <div className="evidence-item">
                <div className="evidence-label">Last Green Commit (Demo)</div>
                <div className="evidence-val">{diagnosis.temporalCorrelation.lastGreenCommit}</div>
              </div>
              <div className="evidence-item">
                <div className="evidence-label">Sample Changed Files</div>
                <div className="evidence-val">
                  {diagnosis.temporalCorrelation.changedFiles.map((file, idx) => (
                    <div key={idx} style={{ color: 'var(--accent-blue)' }}>• {file}</div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="diagnosis-container">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        {onBack ? (
          <button className="btn-action" onClick={onBack}>
            ← Back to Workflow Runs
          </button>
        ) : (
          <div />
        )}
        <span className="badge-pill live">LIVE DIAGNOSIS & PARSER</span>
      </div>

      {!runId && (
        <StatusNotice
          variant="info"
          title="No Workflow Run Selected"
          message="Select a run from Workflow Runs to inspect its jobs and steps, or paste raw CI log output below for stateless parsing and classification."
          actionLabel="View Demo Preview"
          onAction={onSwitchToDemo}
        />
      )}

      {loadingRun && (
        <StatusNotice
          variant="info"
          title={`Loading Run #${runId}...`}
          message="Fetching workflow run details and job steps from FastAPI."
        />
      )}

      {runError && (
        <StatusNotice
          variant={runError.kind === 'auth' || runError.kind === 'rate_limit' ? 'warning' : 'error'}
          title={`Unable to load Run #${runId}${runError.status ? ` (HTTP ${runError.status})` : ''}`}
          message={runError.message}
          actionLabel="View Demo Preview"
          onAction={onSwitchToDemo}
        />
      )}

      {runDetails && (
        <div className="panel">
          <div className="panel-header">
            <div>
              <span className="panel-title">
                Run #{runDetails.id}: {runDetails.name}
              </span>
              <span style={{ marginLeft: '12px', fontSize: '0.8rem', color: 'var(--text-secondary)', fontFamily: 'var(--font-mono)' }}>
                {runDetails.head_branch || '—'} @ {runDetails.head_sha?.slice(0, 7)}
              </span>
            </div>
            <span className={`status-badge ${stepBadge(runDetails.conclusion)}`}>
              {runDetails.conclusion || runDetails.status}
            </span>
          </div>

          {jobs.length === 0 ? (
            <div style={{ padding: '16px', color: 'var(--text-secondary)', fontSize: '0.85rem' }}>
              No jobs were returned for Run #{runDetails.id}.
            </div>
          ) : (
            <div style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                {jobs.map((job) => (
                  <button
                    key={job.id}
                    className={`btn-action ${job.id === selectedJobId ? 'active' : ''}`}
                    onClick={() => setSelectedJobId(job.id)}
                  >
                    {job.name} ({job.conclusion || job.status})
                  </button>
                ))}
              </div>

              {selectedJob && (
                <ul className="step-list">
                  {selectedJob.steps.map((step) => (
                    <li key={step.number} className="step-row">
                      <span>
                        <strong style={{ fontFamily: 'var(--font-mono)', marginRight: '8px' }}>
                          #{step.number}
                        </strong>
                        {step.name}
                      </span>
                      <span className={`status-badge ${stepBadge(step.conclusion)}`}>
                        {step.conclusion || step.status}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}

      {loadingJobAnalysis && (
        <StatusNotice
          variant="info"
          title="Analyzing job logs..."
          message={`Retrieving logs, parsing stack traces, and running FailureClassifier for Job #${selectedJobId}.`}
        />
      )}

      {logsError && (
        <StatusNotice
          variant="warning"
          title={`Live Job Logs Unavailable${logsError.status ? ` (HTTP ${logsError.status})` : ''}`}
          message={`${logsError.message} Showing metadata-only classification where available. You can also paste raw log text below to analyze locally via FastAPI.`}
        />
      )}

      {classification && (
        <div
          className="alert-banner"
          style={
            classification.category === 'No Failure'
              ? {
                  backgroundColor: 'rgba(16, 185, 129, 0.1)',
                  borderColor: 'rgba(16, 185, 129, 0.35)',
                  borderLeftColor: 'var(--accent-green)',
                }
              : undefined
          }
        >
          <div>
            <div className="alert-title" style={classification.category === 'No Failure' ? { color: 'var(--accent-green)' } : undefined}>
              Category: {classification.category}
              {classification.is_ambiguous && (
                <span className="status-badge warning" style={{ marginLeft: '10px' }}>
                  AMBIGUOUS
                </span>
              )}
            </div>
            <div className="alert-subtitle">{classification.explanation}</div>
            {classification.is_ambiguous && classification.alternative_category && (
              <div className="alert-subtitle">
                Competing category: <strong>{classification.alternative_category}</strong> (heuristic score{' '}
                {(classification.alternative_score * 100).toFixed(0)}%)
              </div>
            )}
          </div>
          <div style={{ textAlign: 'right', flexShrink: 0 }}>
            <span style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
              Heuristic Score (not calibrated probability)
            </span>
            <div style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--accent-purple)' }}>
              {(classification.confidence_score * 100).toFixed(0)}%
            </div>
          </div>
        </div>
      )}

      {(parsedError || classification) && (
        <div className="diagnosis-grid">
          <div>
            <div className="panel">
              <div className="panel-header">
                <span className="panel-title">Parsed Error Evidence & Log Context</span>
                {parsedError?.is_truncated && <span className="status-badge warning">TRUNCATED (5 MB CAP)</span>}
              </div>
              <div style={{ padding: '16px' }}>
                {parsedError ? (
                  <>
                    <div style={{ marginBottom: '12px', fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
                      <div>
                        <strong>Exception:</strong>{' '}
                        <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>
                          {parsedError.error_type || 'None detected'}
                        </span>
                      </div>
                      <div>
                        <strong>Normalized Signature:</strong>{' '}
                        <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>
                          {parsedError.normalized_signature || '—'}
                        </span>
                      </div>
                      <div>
                        <strong>Failed Step / Test:</strong>{' '}
                        <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>
                          {parsedError.failed_step || '—'} / {parsedError.failed_test || '—'}
                        </span>
                      </div>
                      <div>
                        <strong>Location:</strong>{' '}
                        <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>
                          {parsedError.file_reference
                            ? `${parsedError.file_reference}${parsedError.line_number ? `:${parsedError.line_number}` : ''}`
                            : '—'}
                        </span>
                      </div>
                    </div>

                    {parsedError.context_lines?.length > 0 ? (
                      <div className="log-viewer">
                        {parsedError.context_lines.map((line, idx) => (
                          <span
                            key={idx}
                            className={`log-line ${
                              parsedError.error_type && line.includes(parsedError.error_type) ? 'error' : ''
                            }`}
                          >
                            {line}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <div style={{ color: 'var(--text-muted)', fontSize: '0.82rem' }}>
                        No log context lines extracted.
                      </div>
                    )}
                  </>
                ) : (
                  <div style={{ color: 'var(--text-secondary)', fontSize: '0.82rem' }}>
                    Parsed log evidence is unavailable because raw job logs could not be retrieved.
                  </div>
                )}
              </div>
            </div>
          </div>

          <div>
            <div className="evidence-box">
              <div className="evidence-title">Classification Evidence</div>

              {classification && (
                <>
                  <div className="evidence-item">
                    <div className="evidence-label">Matched Rules & Signals</div>
                    <div className="evidence-val" style={{ display: 'flex', flexDirection: 'column', gap: '6px', marginTop: '6px' }}>
                      {classification.matched_evidence.map((ev, idx) => (
                        <span key={idx}>• {ev}</span>
                      ))}
                    </div>
                  </div>

                  <div className="evidence-item">
                    <div className="evidence-label">Heuristic Confidence</div>
                    <div className="confidence-meter">
                      <div className="meter-bar">
                        <div
                          className="meter-fill"
                          style={{ width: `${classification.confidence_score * 100}%` }}
                        ></div>
                      </div>
                      <span style={{ fontSize: '0.8rem', fontFamily: 'var(--font-mono)' }}>
                        {(classification.confidence_score * 100).toFixed(0)}%
                      </span>
                    </div>
                  </div>
                </>
              )}

              {parsedError?.stack_trace?.length > 0 && (
                <div className="evidence-item">
                  <div className="evidence-label">Stack Frames ({parsedError.stack_trace.length})</div>
                  <div className="evidence-val" style={{ display: 'flex', flexDirection: 'column', gap: '4px', marginTop: '6px' }}>
                    {parsedError.stack_trace.slice(0, 5).map((frame, idx) => (
                      <span key={idx} style={{ color: 'var(--accent-blue)' }}>
                        {frame.file}
                        {frame.line ? `:${frame.line}` : ''}
                        {frame.function ? ` (${frame.function})` : ''}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <div className="panel">
        <div className="panel-header">
          <span className="panel-title">Stateless Raw Log Parser & Classifier</span>
          <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            Uses POST /api/v1/parser/parse + /api/v1/classifier/classify
          </span>
        </div>
        <form onSubmit={handleManualAnalyze} style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <input
            type="text"
            placeholder="Optional failed step hint (e.g. Run pytest)"
            value={manualStepHint}
            onChange={(e) => setManualStepHint(e.target.value)}
            style={{
              padding: '8px 12px',
              backgroundColor: 'var(--bg-tertiary)',
              border: '1px solid var(--border-color)',
              color: 'var(--text-primary)',
              borderRadius: '6px',
              fontFamily: 'var(--font-mono)',
              fontSize: '0.82rem',
            }}
          />
          <textarea
            className="manual-log-textarea"
            placeholder="Paste raw CI/CD log lines here to parse and classify without needing GitHub log download access..."
            value={manualLogText}
            onChange={(e) => setManualLogText(e.target.value)}
          />
          {manualError && (
            <StatusNotice
              variant="error"
              title="Manual Log Analysis Failed"
              message={manualError.message}
            />
          )}
          <div>
            <button type="submit" className="btn-action active" disabled={manualLoading || !manualLogText.trim()}>
              {manualLoading ? 'Analyzing...' : 'Parse & Classify Log Text'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
