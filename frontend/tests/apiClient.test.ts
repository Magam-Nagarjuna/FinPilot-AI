import test from 'node:test';
import assert from 'node:assert/strict';

import {
  ApiError,
  apiRequest,
  getAccessToken,
  resetClientStateForTests,
  setAccessToken,
  setFetchImplForTests,
  subscribeAuthCleared,
} from '../src/api/client.ts';
import { formatInr, toDecimalNumber } from '../src/types/index.ts';

test('single-flight refresh coalesces concurrent 401s and retries GET once', async () => {
  resetClientStateForTests();
  setAccessToken('expired-token', 900);

  let refreshCalls = 0;
  let resourceCalls = 0;

  setFetchImplForTests(async (input, init) => {
    const url = String(input);
    const headers = (init?.headers ?? {}) as Record<string, string>;

    if (url.endsWith('/auth/refresh')) {
      refreshCalls += 1;
      await new Promise((r) => setTimeout(r, 15));
      return new Response(
        JSON.stringify({
          accessToken: 'fresh-token',
          refreshToken: 'rotated',
          tokenType: 'bearer',
          expiresIn: 900,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      );
    }

    resourceCalls += 1;
    if (headers.Authorization === 'Bearer expired-token') {
      return new Response(
        JSON.stringify({ error: { code: 'invalid_token', message: 'Expired' } }),
        { status: 401, headers: { 'Content-Type': 'application/json' } }
      );
    }

    assert.equal(headers.Authorization, 'Bearer fresh-token');
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  });

  const results = await Promise.all([
    apiRequest<{ ok: boolean }>('/accounts'),
    apiRequest<{ ok: boolean }>('/goals'),
    apiRequest<{ ok: boolean }>('/alerts'),
  ]);

  assert.equal(refreshCalls, 1);
  assert.equal(resourceCalls, 6);
  assert.deepEqual(results, [{ ok: true }, { ok: true }, { ok: true }]);
  assert.equal(getAccessToken(), 'fresh-token');
});

test('non-idempotent financial mutation never auto-retries on 401; idempotent mutation retries once', async () => {
  resetClientStateForTests();
  setAccessToken('expired-token', 900);

  let txPostCount = 0;
  let contribPostCount = 0;

  setFetchImplForTests(async (input, init) => {
    const url = String(input);
    const headers = (init?.headers ?? {}) as Record<string, string>;

    if (url.endsWith('/auth/refresh')) {
      return new Response(
        JSON.stringify({
          accessToken: 'fresh-token',
          refreshToken: 'rotated',
          tokenType: 'bearer',
          expiresIn: 900,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      );
    }

    if (url.endsWith('/transactions')) {
      txPostCount += 1;
      return new Response(
        JSON.stringify({ error: { code: 'invalid_token', message: 'Expired' } }),
        { status: 401, headers: { 'Content-Type': 'application/json' } }
      );
    }

    if (url.endsWith('/goals/g1/contribute')) {
      contribPostCount += 1;
      if (headers.Authorization === 'Bearer expired-token') {
        return new Response(
          JSON.stringify({ error: { code: 'invalid_token', message: 'Expired' } }),
          { status: 401, headers: { 'Content-Type': 'application/json' } }
        );
      }
      return new Response(JSON.stringify({ id: 'c1' }), {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      });
    }

    return new Response(null, { status: 404 });
  });

  await assert.rejects(
    () =>
      apiRequest('/transactions', {
        method: 'POST',
        body: { amount: '100.00' },
      }),
    (err: unknown) => err instanceof ApiError && err.status === 401
  );
  assert.equal(txPostCount, 1);

  setAccessToken('expired-token', 900);
  const res = await apiRequest<{ id: string }>('/goals/g1/contribute', {
    method: 'POST',
    body: { amount: '500.00' },
    headers: { 'Idempotency-Key': 'idem-1234' },
    idempotent: true,
  });
  assert.equal(res.id, 'c1');
  assert.equal(contribPostCount, 2);
});

test('failed refresh clears access token and notifies auth listeners', async () => {
  resetClientStateForTests();
  setAccessToken('expired-token', 900);
  let clearedEvents = 0;
  subscribeAuthCleared(() => {
    clearedEvents += 1;
  });

  setFetchImplForTests(async () => {
    return new Response(
      JSON.stringify({ error: { code: 'invalid_refresh_token', message: 'Revoked' } }),
      { status: 401, headers: { 'Content-Type': 'application/json' } }
    );
  });

  await assert.rejects(
    () => apiRequest('/dashboard/summary'),
    (err: unknown) => err instanceof ApiError && err.status === 401
  );
  assert.equal(getAccessToken(), null);
  assert.equal(clearedEvents, 1);
});

test('decimal formatting helpers safely handle backend JSON strings', () => {
  assert.equal(toDecimalNumber('12345.67'), 12345.67);
  assert.equal(toDecimalNumber(null), 0);
  assert.equal(formatInr('68450.50'), '68,450.5');
});
