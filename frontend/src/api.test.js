import assert from 'node:assert/strict';
import { test } from 'node:test';

import { ApiError, apiRequest, getErrorMessage } from './api.js';

async function withMockedFetch(mockFetch, run) {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = mockFetch;
  try {
    await run();
  } finally {
    globalThis.fetch = originalFetch;
  }
}

test('apiRequest adds the session header and returns JSON', async () => {
  await withMockedFetch(async (url, options) => {
    assert.equal(url, 'https://documents.example/api/documents');
    assert.equal(options.headers.get('X-Session-ID'), 'session-token');
    return new Response(JSON.stringify({ documents: [] }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }, async () => {
    const result = await apiRequest('/api/documents', {
      baseUrl: 'https://documents.example',
      sessionId: 'session-token',
    });
    assert.deepEqual(result, { documents: [] });
  });
});

test('apiRequest converts server details to a safe user-facing message', async () => {
  await withMockedFetch(async () => new Response(
    JSON.stringify({ detail: 'AZURE_OPENAI_API_KEY is missing.' }),
    { status: 503, headers: { 'Content-Type': 'application/json' } },
  ), async () => {
    await assert.rejects(
      apiRequest('/api/ask'),
      (error) => {
        assert.ok(error instanceof ApiError);
        assert.equal(
          getErrorMessage(error),
          'The document service is temporarily unavailable. Please try again later.',
        );
        assert.equal(getErrorMessage(error).includes('AZURE_OPENAI'), false);
        return true;
      },
    );
  });
});

test('apiRequest handles empty success responses', async () => {
  await withMockedFetch(async () => new Response(null, { status: 204 }), async () => {
    assert.equal(await apiRequest('/api/session', { method: 'DELETE' }), null);
  });
});
