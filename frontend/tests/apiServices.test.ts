import test from 'node:test';
import assert from 'node:assert/strict';

import {
  ApiError,
  apiRequest,
  getAccessToken,
  refreshAccessToken,
  resetClientStateForTests,
  setAccessToken,
  setFetchImplForTests,
} from '../src/api/client.ts';
import { formatInr, toDecimalNumber } from '../src/types/index.ts';

test('CSRF custom header X-Requested-With and Authorization Bearer are sent cleanly', async () => {
  resetClientStateForTests();
  setAccessToken('jwt-abc-123', 900);

  let capturedUrl = '';
  let capturedHeaders: Record<string, string> = {};
  let capturedMethod = '';

  setFetchImplForTests(async (input, init) => {
    capturedUrl = String(input);
    capturedMethod = String(init?.method ?? 'GET');
    capturedHeaders = (init?.headers ?? {}) as Record<string, string>;
    return new Response(
      JSON.stringify({ id: 'u1', email: 'a@b.com', fullName: 'Tester', planLabel: 'Core' }),
      { status: 200, headers: { 'Content-Type': 'application/json' } }
    );
  });

  await apiRequest('/auth/me');
  assert.ok(capturedUrl.endsWith('/auth/me'));
  assert.equal(capturedMethod, 'GET');
  assert.equal(capturedHeaders['X-Requested-With'], 'XMLHttpRequest');
  assert.equal(capturedHeaders.Authorization, 'Bearer jwt-abc-123');
});

test('refreshAccessToken attaches credentials include and CSRF X-Requested-With header', async () => {
  resetClientStateForTests();

  let refreshHeaders: Record<string, string> = {};
  let refreshCreds: RequestCredentials | undefined;
  setFetchImplForTests(async (_input, init) => {
    refreshHeaders = (init?.headers ?? {}) as Record<string, string>;
    refreshCreds = init?.credentials;
    return new Response(
      JSON.stringify({
        accessToken: 'rotated-jwt',
        refreshToken: 'opaque-rt',
        tokenType: 'bearer',
        expiresIn: 900,
      }),
      { status: 200, headers: { 'Content-Type': 'application/json' } }
    );
  });

  const token = await refreshAccessToken();
  assert.equal(token, 'rotated-jwt');
  assert.equal(getAccessToken(), 'rotated-jwt');
  assert.equal(refreshCreds, 'include');
  assert.equal(refreshHeaders['X-Requested-With'], 'XMLHttpRequest');
});

test('proactive near-expiry token triggers refresh before sending mutation request', async () => {
  resetClientStateForTests();
  // Set token that expires in 5 seconds (inside 15s proactive refresh window)
  setAccessToken('about-to-expire', 5);

  const authHeadersSeen: string[] = [];
  setFetchImplForTests(async (input, init) => {
    const url = String(input);
    const headers = (init?.headers ?? {}) as Record<string, string>;
    if (url.endsWith('/auth/refresh')) {
      return new Response(
        JSON.stringify({
          accessToken: 'proactively-refreshed-jwt',
          refreshToken: 'rt2',
          tokenType: 'bearer',
          expiresIn: 900,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      );
    }
    authHeadersSeen.push(headers.Authorization ?? '');
    return new Response(JSON.stringify({ id: 'tx-1' }), {
      status: 201,
      headers: { 'Content-Type': 'application/json' },
    });
  });

  const res = await apiRequest<{ id: string }>('/transactions', {
    method: 'POST',
    body: { amount: '125.00' },
  });
  assert.equal(res.id, 'tx-1');
  assert.deepEqual(authHeadersSeen, ['Bearer proactively-refreshed-jwt']);
});

test('structured FastAPI error details and AbortSignal cancellation propagate faithfully', async () => {
  resetClientStateForTests();
  setAccessToken('jwt-err', 900);

  setFetchImplForTests(async () =>
    new Response(
      JSON.stringify({
        error: { code: 'insufficient_balance', message: 'Account balance too low.', details: { available: '10.00' } },
      }),
      { status: 400, headers: { 'Content-Type': 'application/json' } }
    )
  );

  await assert.rejects(
    () => apiRequest('/transactions', { method: 'POST', body: { amount: '500.00' } }),
    (err: unknown) =>
      err instanceof ApiError &&
      err.status === 400 &&
      err.code === 'insufficient_balance' &&
      err.message === 'Account balance too low.'
  );

  const ac = new AbortController();
  ac.abort();
  setFetchImplForTests(async (_input, init) => {
    if (init?.signal?.aborted) {
      throw new DOMException('Aborted', 'AbortError');
    }
    return new Response('{}', { status: 200 });
  });
  await assert.rejects(
    () => apiRequest('/transactions', { signal: ac.signal }),
    (err: unknown) => err instanceof DOMException && err.name === 'AbortError'
  );
});

test('currency and decimal conversion helpers handle edge values safely', () => {
  assert.equal(formatInr('123456.78'), '1,23,456.78');
  assert.equal(formatInr(0), '0');
  assert.equal(toDecimalNumber('42.50'), 42.5);
  assert.equal(toDecimalNumber('not-a-number'), 0);
});
