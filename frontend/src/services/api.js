const DEFAULT_BASE_URL = 'http://127.0.0.1:8000';

export function getApiBaseUrl() {
  const configured =
    typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.VITE_API_BASE_URL
      ? import.meta.env.VITE_API_BASE_URL
      : DEFAULT_BASE_URL;
  return configured.replace(/\/+$/, '');
}

export function getDefaultRepoConfig() {
  const env = (typeof import.meta !== 'undefined' && import.meta.env) || {};
  return {
    owner: env.VITE_DEFAULT_OWNER || 'nidhichougule',
    repo: env.VITE_DEFAULT_REPO || 'PipelineSage-demo',
  };
}

export class ApiError extends Error {
  constructor({ status, code, message, kind }) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.kind = kind;
  }
}

export function classifyHttpError(status, detail) {
  const cleanDetail = detail || `Backend request failed with HTTP ${status}.`;
  if (status === 401 || status === 403) {
    return new ApiError({
      status,
      code: 'AUTH_OR_PERMISSION_DENIED',
      kind: 'auth',
      message: `${cleanDetail} (Ensure backend GitHub credentials have read-only Actions & metadata access if accessing restricted logs.)`,
    });
  }
  if (status === 404) {
    return new ApiError({
      status,
      code: 'NOT_FOUND',
      kind: 'not_found',
      message: cleanDetail,
    });
  }
  if (status === 410) {
    return new ApiError({
      status,
      code: 'LOGS_EXPIRED',
      kind: 'unavailable',
      message: cleanDetail,
    });
  }
  if (status === 429) {
    return new ApiError({
      status,
      code: 'RATE_LIMITED',
      kind: 'rate_limit',
      message: cleanDetail,
    });
  }
  if (status >= 500) {
    return new ApiError({
      status,
      code: 'SERVER_ERROR',
      kind: 'server',
      message: cleanDetail,
    });
  }
  return new ApiError({
    status,
    code: 'REQUEST_ERROR',
    kind: 'client',
    message: cleanDetail,
  });
}

function buildQuery(params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value));
    }
  });
  const qs = search.toString();
  return qs ? `?${qs}` : '';
}

export async function requestJson(path, options = {}, baseUrl = getApiBaseUrl()) {
  const url = `${baseUrl.replace(/\/+$/, '')}${path}`;
  let response;
  try {
    response = await fetch(url, {
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
      ...options,
    });
  } catch (err) {
    throw new ApiError({
      status: 0,
      code: 'NETWORK_ERROR',
      kind: 'network',
      message: `Unable to reach FastAPI backend at ${baseUrl}. Confirm the backend server is running.`,
    });
  }

  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const detail = payload && typeof payload.detail === 'string' ? payload.detail : null;
    throw classifyHttpError(response.status, detail);
  }

  return payload;
}

export function checkHealth(baseUrl) {
  return requestJson('/health', {}, baseUrl);
}

export function fetchRepository({ owner, repo } = {}, baseUrl) {
  return requestJson(`/api/v1/github/repo${buildQuery({ owner, repo })}`, {}, baseUrl);
}

export function fetchWorkflowRuns({ owner, repo, status, page = 1, perPage = 20 } = {}, baseUrl) {
  return requestJson(
    `/api/v1/github/runs${buildQuery({ owner, repo, status, page, per_page: perPage })}`,
    {},
    baseUrl
  );
}

export function fetchWorkflowRun(runId, { owner, repo } = {}, baseUrl) {
  return requestJson(`/api/v1/github/runs/${runId}${buildQuery({ owner, repo })}`, {}, baseUrl);
}

export function fetchRunJobs(runId, { owner, repo } = {}, baseUrl) {
  return requestJson(`/api/v1/github/runs/${runId}/jobs${buildQuery({ owner, repo })}`, {}, baseUrl);
}

export function parseJobLogs(jobId, { owner, repo } = {}, baseUrl) {
  return requestJson(`/api/v1/parser/jobs/${jobId}${buildQuery({ owner, repo })}`, {}, baseUrl);
}

export function classifyJobFailure(jobId, { owner, repo } = {}, baseUrl) {
  return requestJson(`/api/v1/classifier/jobs/${jobId}${buildQuery({ owner, repo })}`, {}, baseUrl);
}

export function parseRawLogs(rawLogs, failedStepHint = null, baseUrl) {
  return requestJson(
    '/api/v1/parser/parse',
    {
      method: 'POST',
      body: JSON.stringify({ raw_logs: rawLogs, failed_step_hint: failedStepHint }),
    },
    baseUrl
  );
}

export function classifyFailure({ parsedError = null, rawLogs = null, failedStepHint = null, jobConclusion = null }, baseUrl) {
  return requestJson(
    '/api/v1/classifier/classify',
    {
      method: 'POST',
      body: JSON.stringify({
        parsed_error: parsedError,
        raw_logs: rawLogs,
        failed_step_hint: failedStepHint,
        job_conclusion: jobConclusion,
      }),
    },
    baseUrl
  );
}
