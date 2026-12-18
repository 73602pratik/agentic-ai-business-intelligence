// Explicit integration test. Creates one conversation and may start a warehouse.
import { readFileSync } from 'node:fs';
import { parseEnv } from 'node:util';
import assert from 'node:assert/strict';

const origin = 'http://127.0.0.1:3000';
const secrets = parseEnv(readFileSync('.env.local', 'utf8'));

async function login(username) {
  const response = await fetch(origin + '/api/session', {
    method: 'POST',
    headers: { Origin: origin, 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password: secrets['BI_PASSWORD_' + username.toUpperCase()] }),
  });
  assert.equal(response.status, 200, 'Failed to sign in as ' + username);
  assert.equal((await response.json()).user, username);
  const cookie = response.headers.get('set-cookie').split(';')[0];
  return async function call(path, body, status = 200) {
    const res = await fetch(origin + '/api/v1/' + path, {
      method: body ? 'POST' : 'GET',
      headers: { Origin: origin, Cookie: cookie, 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
    });
    const result = await res.json();
    if (res.status !== status)
      throw Error(
        path +
          ' returned ' +
          res.status +
          ' ' +
          result?.detail?.code +
          ' ' +
          (res.headers.get('x-request-id') ?? ''),
      );
    return result;
  };
}

const account = await login('user_a');
const second = await login('user_b');
assert.equal((await account('health')).status, 'healthy');
assert.ok((await account('analytics/metrics')).some((m) => m.metric_id === 'net_revenue'));
console.log('Both logins, backend health and metric catalog passed.');
const scalar = await account('analytics/query', {
  metric: 'net_revenue',
  start_date: '2011-01-01',
  end_date_exclusive: '2012-01-01',
});
assert.equal(Number(scalar.value), 9020933.034);
console.log('Databricks structured query matched the 2011 benchmark.');
const { id } = await account(
  'conversations',
  { title: 'Monthly revenue trends · integration check' },
  201,
);
await second('conversations/' + id + '/messages', undefined, 404);
console.log('Conversation created. The other account cannot read it.');
const ask = (question) => account('chat', { question, conversation_id: id });
const monthly = await ask('Show monthly net revenue from January to November 2011.');
assert.equal(monthly.status, 'success');
assert.equal(monthly.analytics.rows.length, 11);
console.log('Live agent returned eleven monthly rows.');
const followup = await ask('What about 2010?');
assert.equal(followup.analytics?.metric_id, 'net_revenue');
assert.match(followup.analytics.start_date, /^2010/);
console.log('Follow-up retained the metric and changed the year.');
const history = await account('conversations/' + id + '/messages?limit=100');
assert.ok(history.messages.length >= 4);
assert.equal(history.messages.at(-1).response_payload?.analytics?.metric_id, 'net_revenue');
console.log('Persisted chat and structured response verified.');
