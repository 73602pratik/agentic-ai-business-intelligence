import assert from 'node:assert/strict';
import test, { beforeEach, type TestContext } from 'node:test';
import { NextRequest } from 'next/server';
import * as auth from '../src/app/api/session/route';
import * as proxy from '../src/app/api/v1/[...path]/route';

const origin = 'https://bi.example';
const api = 'http://127.0.0.1:8002';
const path = '/api/session';
const accounts = {
  user_a: { username: 'user_a', password: 'example password A' },
  user_b: { username: 'user_b', password: 'example password B' },
};

beforeEach(() => {
  delete process.env.BI_PUBLIC_HOST;
  // Node's test runner runs each file in its own process. Never use real secrets or services.
  process.env.BI_BACKEND_URL = api;
  process.env.BI_API_KEY_USER_A = 'a'.repeat(32);
  process.env.BI_API_KEY_USER_B = 'b'.repeat(32);
  process.env.BI_PASSWORD_USER_A = accounts.user_a.password;
  process.env.BI_PASSWORD_USER_B = accounts.user_b.password;
});

function req(
  route: string,
  options: { cookie?: string; data?: unknown; from?: string; method?: string } = {},
) {
  return new NextRequest(origin + route, {
    method: options.method ?? (options.data ? 'POST' : 'GET'),
    headers: {
      origin: options.from ?? origin,
      cookie: options.cookie ?? '',
      'content-type': 'application/json',
      'x-api-key': 'untrusted',
    },
    body: JSON.stringify(options.data),
  });
}

function call(route: string, cookie: string, data?: unknown, method?: string) {
  const request = req('/api/v1/' + route, { data, cookie, method });
  const params = Promise.resolve({ path: route.split('?')[0].split('/') });
  if (method === 'PUT') return proxy.PUT(request, { params });
  return data ? proxy.POST(request, { params }) : proxy.GET(request, { params });
}

test('public proxy pins the external HTTPS origin across the internal HTTP hop', async (t) => {
  mockBackend(t);
  process.env.BI_PUBLIC_HOST = 'bi.example';
  const post = (host: string, from: string) =>
    auth.POST(new NextRequest('http://frontend:3000/api/session', {
      method: 'POST',
      headers: { host, origin: from, 'content-type': 'application/json', 'x-forwarded-host': 'bi.example' },
      body: JSON.stringify(accounts.user_a),
    }));
  assert.equal((await post('other.example', origin)).status, 403);
  assert.equal((await post('bi.example', 'http://bi.example')).status, 403);
  assert.equal((await post('bi.example', 'https://other.example')).status, 403);
  const reply = await post('bi.example', origin);
  assert.equal(reply.status, 200);
  assert.match(reply.headers.get('set-cookie')!, /; Secure/i);
});

function mockBackend(t: TestContext) {
  return t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ count: 0, conversations: [] }, { headers: { 'x-request-id': 'abcd' } }),
  );
}

async function login(username: keyof typeof accounts) {
  const reply = await auth.POST(req(path, { data: accounts[username] }));
  assert.equal(reply.status, 200);
  assert.deepEqual(await reply.json(), { configured: true, user: username });
  const cookie = reply.headers.get('set-cookie')!;
  assert.match(cookie, /HttpOnly/);
  assert.match(cookie, /SameSite=strict/i);
  assert.match(cookie, /Secure/);
  assert.ok(!cookie.includes(process.env.BI_API_KEY_USER_A!));
  return cookie.split(';')[0];
}

test('missing keys, duplicate accounts, cross-site requests and bad passwords fail closed', async (t) => {
  const fetch = mockBackend(t);
  const data = accounts.user_a;
  assert.equal((await auth.POST(req(path, { data, from: 'https://elsewhere.example' }))).status, 403);
  assert.equal((await auth.POST(req(path, { data: { ...data, password: 'wrong' } }))).status, 401);
  process.env.BI_API_KEY_USER_B = process.env.BI_API_KEY_USER_A;
  assert.equal((await auth.POST(req(path, { data }))).status, 503);
  delete process.env.BI_API_KEY_USER_A;
  delete process.env.BI_API_KEY_USER_B;
  assert.deepEqual(await auth.GET(req(path)).json(), { configured: false, user: null });
  assert.equal((await call('analytics/query', '', {})).status, 401);
  assert.equal(fetch.mock.callCount(), 0);
});

test("signed sessions select only the authenticated user's key and never forward browser headers", async (t) => {
  const fetch = mockBackend(t);
  const a = await login('user_a');
  const b = await login('user_b');
  assert.equal(fetch.mock.calls[0].arguments[0], api + '/api/v1/conversations?limit=1');
  assert.deepEqual(await auth.GET(req(path, { cookie: a })).json(), {
    configured: true,
    user: 'user_a',
  });
  const data = { question: 'Show monthly net revenue for 2011.' };
  const result = await call('chat', b, data);
  assert.equal(result.headers.get('x-request-id'), 'abcd');
  assert.match(result.headers.get('cache-control')!, /no-store/);
  await call('conversations?limit=100', a);
  const [url, post] = fetch.mock.calls[2].arguments;
  assert.equal(url, api + '/api/v1/chat');
  assert.ok(post);
  assert.equal(post.method, 'POST');
  assert.equal(post.body, JSON.stringify(data));
  assert.equal(post.redirect, 'error');
  assert.deepEqual(post.headers, {
    'Content-Type': 'application/json',
    'X-API-Key': process.env.BI_API_KEY_USER_B,
  });
  const read = new Headers(fetch.mock.calls[3].arguments[1]?.headers);
  assert.equal(read.get('X-API-Key'), process.env.BI_API_KEY_USER_A);
  const logout = auth.DELETE(req(path, { cookie: a, method: 'DELETE' }));
  assert.match(logout.headers.get('set-cookie')!, /Max-Age=0/);
});

test('readiness requires a session and forwards safe timing and status information', async (t) => {
  const fetch = mockBackend(t);
  assert.equal((await call('health/ready', '')).status, 401);
  const cookie = await login('user_a');
  fetch.mock.mockImplementation(async () =>
    Response.json(
      { detail: 'private database info' },
      {
        status: 503,
        headers: { 'x-request-id': 'abcd', 'x-response-time-ms': '13.25' },
      },
    ),
  );
  const result = await call('health/ready', cookie);
  assert.equal(fetch.mock.calls[1].arguments[0], api + '/api/v1/health/ready');
  assert.equal(result.status, 503);
  assert.equal(result.headers.get('x-response-time-ms'), '13.25');
  assert.equal(result.headers.get('x-request-id'), 'abcd');
  assert.doesNotMatch(await result.text(), /private database info/);
  assert.equal((await call('health/ready', cookie, {})).status, 404);
  assert.equal(fetch.mock.callCount(), 2);
});

test('tampering, expiry and key rotation invalidate the session', async (t) => {
  const fetch = mockBackend(t);
  const cookie = await login('user_a');
  assert.equal((await call('chat', cookie.replace('user_a', 'user_b'), {})).status, 401);
  const now = Date.now();
  const clock = t.mock.method(Date, 'now', () => now + 9 * 60 * 60_000);
  assert.equal((await call('conversations', cookie)).status, 401);
  clock.mock.restore();
  process.env.BI_API_KEY_USER_A = 'z'.repeat(32);
  assert.equal((await call('conversations', cookie)).status, 401);
  assert.equal(fetch.mock.callCount(), 1);
});

test('only documented methods, IDs, limits and bounded JSON bodies can reach FastAPI', async (t) => {
  const fetch = mockBackend(t);
  const cookie = await login('user_b');
  assert.equal((await call('health', cookie, {})).status, 404);
  assert.equal((await call('chat', cookie)).status, 404);
  assert.equal((await call('conversations/invalid/messages', cookie)).status, 404);
  assert.equal((await call('conversations?limit=101', cookie)).status, 422);
  assert.equal((await call('conversations?limit=100&owner_id=user_a', cookie)).status, 422);
  assert.equal((await call('chat', cookie, { question: 'a'.repeat(16_384) })).status, 400);
  assert.equal(fetch.mock.callCount(), 1);
  assert.equal(
    (await call('conversations/69ac294c-c02a-4634-b9c4-331d647eca79/messages?limit=1', cookie)).status,
    200,
  );
});

test('failed verification never creates a session, and internal errors stay private', async (t) => {
  const fetch = mockBackend(t);
  const cookie = await login('user_a');
  fetch.mock.mockImplementation(async () =>
    Response.json(
      { detail: { code: 'CONVERSATION_CONFLICT', message: 'private details' } },
      { status: 409 },
    ),
  );
  const response = await call('chat', cookie, { question: 'Try again' });
  assert.equal(response.status, 409);
  assert.doesNotMatch(await response.text(), /private details/);
  fetch.mock.mockImplementation(async () =>
    Response.json({ detail: { code: 'UNAUTHORIZED' } }, { status: 401 }),
  );
  const denied = await auth.POST(req(path, { data: accounts.user_a }));
  assert.equal(denied.status, 503);
  assert.equal(denied.headers.get('set-cookie'), null);
  fetch.mock.mockImplementation(async () => {
    throw new Error('private details');
  });
  const failed = await auth.POST(req(path, { data: accounts.user_a }));
  assert.equal(failed.status, 502);
  assert.equal(failed.headers.get('set-cookie'), null);
  assert.doesNotMatch(await failed.text(), /private details/);
});

test('repeated failures temporarily throttle only the affected account', async (t) => {
  const fetch = mockBackend(t);
  const data = { username: 'user_a', password: 'wrong' };
  for (let attempt = 0; attempt < 10; attempt++) {
    assert.equal((await auth.POST(req(path, { data }))).status, 401);
  }
  assert.equal((await auth.POST(req(path, { data: accounts.user_a }))).status, 429);
  assert.equal(fetch.mock.callCount(), 0);
  await login('user_b');
  const now = Date.now();
  t.mock.method(Date, 'now', () => now + 61_000);
  await login('user_a');
});

const thread = '69ac294c-c02a-4634-b9c4-331d647eca79';
const message = '4109a58a-2f55-4053-8692-efdd272634aa';
const feedback = `conversations/${thread}/messages/${message}/feedback`;

test('only the signed-in account can PUT a single valid rating to a message', async (t) => {
  const fetch = mockBackend(t);
  const cookie = await login('user_b');
  const up = { rating: 'up' };
  assert.equal((await call(feedback, '', up, 'PUT')).status, 401);
  const otherOrigin = req('/api/v1/' + feedback, {
    from: 'https://elsewhere.example',
    data: up,
    method: 'PUT',
    cookie,
  });
  const params = Promise.resolve({ path: feedback.split('/') });
  assert.equal((await proxy.PUT(otherOrigin, { params })).status, 403);
  assert.equal((await call(feedback, cookie, up)).status, 404);
  assert.equal((await call(feedback, cookie)).status, 404);
  assert.equal((await call('chat', cookie, up, 'PUT')).status, 404);
  for (const id of [thread, message]) {
    assert.equal((await call(feedback.replace(id, 'invalid'), cookie, up, 'PUT')).status, 404);
  }
  assert.equal((await call(feedback + '?limit=1', cookie, up, 'PUT')).status, 422);
  for (const data of [{}, { rating: 'maybe' }, { rating: false }, { ...up, owner_id: 'user_a' }]) {
    assert.equal((await call(feedback, cookie, data, 'PUT')).status, 422);
  }
  assert.equal(fetch.mock.callCount(), 1);
  for (const rating of ['up', 'down', null]) {
    fetch.mock.mockImplementation(async () => Response.json({ rating }));
    const result = await call(feedback, cookie, { rating }, 'PUT');
    assert.deepEqual(await result.json(), { rating });
    const [url, options] = fetch.mock.calls.at(-1)!.arguments;
    assert.equal(url, api + '/api/v1/' + feedback);
    assert.equal(options?.method, 'PUT');
    assert.equal(options?.body, JSON.stringify({ rating }));
    assert.equal(new Headers(options?.headers).get('x-api-key'), process.env.BI_API_KEY_USER_B);
  }
});

test('chat relays progress before completion and cancels the upstream body on disconnect', async (t) => {
  const fetch = mockBackend(t);
  const cookie = await login('user_a');
  const data = { question: 'Revenue in 2011?', conversation_id: thread };
  assert.equal((await call('chat/stream', '', data)).status, 401);
  assert.equal((await call('chat/stream', cookie)).status, 404);
  assert.equal(fetch.mock.callCount(), 1);
  const first = 'event: progress\ndata: {"stage":"routing"}\n\n';
  const cancel = t.mock.fn();
  const body = new ReadableStream({
    start(controller) {
      controller.enqueue(new TextEncoder().encode(first));
    },
    cancel,
  });
  fetch.mock.mockImplementation(
    async () =>
      new Response(body, {
        headers: { 'content-type': 'text/event-stream', 'set-cookie': 'private', 'x-request-id': '123' },
      }),
  );
  const disconnect = new AbortController();
  const request = new NextRequest(origin + '/api/v1/chat/stream', {
    method: 'POST',
    headers: { cookie, origin, 'content-type': 'application/json' },
    body: JSON.stringify(data),
    signal: disconnect.signal,
  });
  const result = await proxy.POST(request, { params: Promise.resolve({ path: ['chat', 'stream'] }) });
  const [url, options] = fetch.mock.calls[1].arguments;
  assert.equal(url, api + '/api/v1/chat/stream');
  assert.equal(options?.body, JSON.stringify(data));
  assert.equal(new Headers(options?.headers).get('x-api-key'), process.env.BI_API_KEY_USER_A);
  assert.equal(result.headers.get('x-request-id'), '123');
  assert.equal(result.headers.get('set-cookie'), null);
  assert.equal(result.headers.get('x-accel-buffering'), 'no');
  assert.match(result.headers.get('content-type')!, /^text\/event-stream/);
  assert.match(result.headers.get('cache-control')!, /no-store/);
  const reader = result.body!.getReader();
  assert.equal(new TextDecoder().decode((await reader.read()).value), first);
  disconnect.abort();
  await assert.rejects(reader.read(), { name: 'AbortError' });
  assert.equal(options?.signal?.aborted, true);
  assert.equal(cancel.mock.callCount(), 1);
});

test('stream startup rejects unexpected content and redacts HTTP errors', async (t) => {
  const fetch = mockBackend(t);
  const cookie = await login('user_a');
  const data = { question: 'Revenue in 2011?' };
  fetch.mock.mockImplementation(async () => new Response('private upstream body'));
  const invalid = await call('chat/stream', cookie, data);
  assert.equal(invalid.status, 502);
  assert.doesNotMatch(await invalid.text(), /private/);
  fetch.mock.mockImplementation(async () =>
    Response.json(
      { detail: { code: 'CONVERSATION_NOT_FOUND', message: 'private upstream body' } },
      { status: 404 },
    ),
  );
  const missing = await call('chat/stream', cookie, data);
  assert.equal(missing.status, 404);
  assert.doesNotMatch(await missing.text(), /private/);
});
