import test from 'node:test';
import assert from 'node:assert/strict';

import {
  ApiError,
  checkHealth,
  classifyFailure,
  fetchRunJobs,
  fetchWorkflowRuns,
  parseJobLogs,
  parseRawLogs,
} from './api.js';

function withMockFetch(impl, fn) {
  const original = globalThis.fetch;
  globalThis.fetch = impl;
  return Promise.resolve()
    .then(fn)
    .finally(() => {
      globalThis.fetch = original;
    });
}

test('fetchWorkflowRuns handles success and empty responses', async () => {
  await withMockFetch(
    async (url, options) => {
      assert.match(url, /\/api\/v1\/github\/runs\?owner=o&repo=r&page=1&per_page=20$/);
      assert.equal(options.headers.Authorization, undefined);
      return new Response(JSON.stringify({ total_count: 0, page: 1, per_page: 20, runs: [] }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    },
    async () => {
      const data = await fetchWorkflowRuns({ owner: 'o', repo: 'r' }, 'http://127.0.0.1:8000');
      assert.equal(data.total_count, 0);
      assert.deepEqual(data.runs, []);
    }
  );
});

test('parseJobLogs maps 401 and 403 to explicit auth/permission unavailable error', async () => {
  for (const status of [401, 403]) {
    await withMockFetch(
      async () =>
        new Response(JSON.stringify({ detail: 'Must have actions:read permission.' }), {
          status,
          headers: { 'Content-Type': 'application/json' },
        }),
      async () => {
        await assert.rejects(
          () => parseJobLogs(12345, { owner: 'o', repo: 'r' }, 'http://127.0.0.1:8000'),
          (err) => {
            assert.ok(err instanceof ApiError);
            assert.equal(err.status, status);
            assert.equal(err.kind, 'auth');
            assert.match(err.message, /actions:read/);
            return true;
          }
        );
      }
    );
  }
});

test('fetchRunJobs maps 404, 429, and 500 states accurately', async () => {
  const cases = [
    { status: 404, expectedKind: 'not_found', detail: 'Run not found' },
    { status: 429, expectedKind: 'rate_limit', detail: 'Rate limit exceeded' },
    { status: 500, expectedKind: 'server', detail: 'Internal server error' },
  ];

  for (const tc of cases) {
    await withMockFetch(
      async () =>
        new Response(JSON.stringify({ detail: tc.detail }), {
          status: tc.status,
          headers: { 'Content-Type': 'application/json' },
        }),
      async () => {
        await assert.rejects(
          () => fetchRunJobs(99, { owner: 'o', repo: 'r' }, 'http://127.0.0.1:8000'),
          (err) => {
            assert.ok(err instanceof ApiError);
            assert.equal(err.status, tc.status);
            assert.equal(err.kind, tc.expectedKind);
            assert.match(err.message, new RegExp(tc.detail));
            return true;
          }
        );
      }
    );
  }
});

test('checkHealth maps network failure cleanly', async () => {
  await withMockFetch(
    async () => {
      throw new TypeError('Failed to fetch');
    },
    async () => {
      await assert.rejects(
        () => checkHealth('http://127.0.0.1:8000'),
        (err) => {
          assert.ok(err instanceof ApiError);
          assert.equal(err.kind, 'network');
          assert.equal(err.status, 0);
          return true;
        }
      );
    }
  );
});

test('stateless parseRawLogs and classifyFailure send expected JSON payloads', async () => {
  const calls = [];
  await withMockFetch(
    async (url, options) => {
      calls.push({ url, body: JSON.parse(options.body) });
      if (url.endsWith('/api/v1/parser/parse')) {
        return new Response(JSON.stringify({ has_error: true, error_type: 'SyntaxError' }), { status: 200 });
      }
      return new Response(
        JSON.stringify({
          category: 'Syntax',
          confidence_score: 0.9,
          matched_evidence: ['SyntaxError'],
          is_ambiguous: false,
          explanation: 'Syntax issue',
        }),
        { status: 200 }
      );
    },
    async () => {
      const parsed = await parseRawLogs('SyntaxError: invalid syntax', 'Lint', 'http://127.0.0.1:8000');
      const cls = await classifyFailure(
        { parsedError: parsed, failedStepHint: 'Lint', jobConclusion: 'failure' },
        'http://127.0.0.1:8000'
      );
      assert.equal(parsed.error_type, 'SyntaxError');
      assert.equal(cls.category, 'Syntax');
      assert.equal(calls.length, 2);
      assert.equal(calls[0].body.failed_step_hint, 'Lint');
      assert.equal(calls[1].body.job_conclusion, 'failure');
    }
  );
});
