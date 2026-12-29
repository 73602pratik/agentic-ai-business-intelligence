// --ready verifies sign-in and storage without creating data or waking Databricks.
import assert from 'node:assert/strict';
import { parseArgs } from 'node:util';
import { origin, passwordFor, production } from './live-target.cjs';
import reference from '../src/lib/sample/aggregates.json' with { type: 'json' };

const { values } = parseArgs({
  options: { ready: { type: 'boolean' }, model: { type: 'boolean' }, customers: { type: 'boolean' } },
});
if (values.ready && (values.model || values.customers))
  throw Error('--ready cannot be combined with warehouse checks.');

const timings = [];
async function request(step, path, { body, cookie, status = 200 } = {}) {
  const start = performance.now();
  const response = await fetch(origin + '/api/' + path, {
    method: body ? 'POST' : 'GET',
    headers: { Origin: origin, 'Content-Type': 'application/json', ...(cookie && { Cookie: cookie }) },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(body && cookie ? 125_000 : 20_000),
    redirect: 'error',
  }).catch((err) => {
    throw Error(step + (err.name === 'TimeoutError' ? ' timed out' : ' could not reach ' + origin));
  });
  const data = await response.json().catch(() => null);
  const ms = Math.round(performance.now() - start);
  const api = response.headers.get('x-response-time-ms');
  const sql = data?.analytics?.execution_time_ms;
  timings.push({
    step,
    HTTP: response.status,
    'total ms': ms,
    'API ms': api && Number.isFinite(Number(api)) ? Math.round(Number(api)) : '-',
    'warehouse ms': data?.cache_hit ? 'cached' : Number.isFinite(sql) ? Math.round(sql) : '-',
  });
  if (response.status !== status || !data) {
    const code = data?.detail?.code;
    const id = response.headers.get('x-request-id');
    const reason = /^[A-Z_]{1,60}$/.test(code) ? code : 'Unexpected response';
    const trace = /^[a-f0-9]{32}$/.test(id) ? ' (request ' + id + ')' : '';
    throw Error(step + ' failed with HTTP ' + response.status + ' ' + reason + trace);
  }
  return { data, response };
}

async function login(username) {
  const { data, response } = await request('Login ' + username, 'session', {
    body: { username, password: passwordFor(username) },
  });
  assert.ok(data.user === username, 'Unexpected session owner');
  const cookie = response.headers.get('set-cookie')?.split(';')[0];
  assert.ok(cookie, 'No session cookie');
  return async (step, path, body, status) =>
    (await request(step, 'v1/' + path, { body, cookie, status })).data;
}

function checkMonths(answer, year) {
  assert.equal(answer.status, 'success');
  assert.equal(answer.cache_hit, false);
  const result = answer.analytics;
  assert.equal(result.metric_id, 'net_revenue');
  assert.equal(result.start_date, year + '-01-01');
  assert.equal(result.end_date_exclusive, year + '-12-01');
  assert.equal(result.rows.length, 11);
  const amounts = new Map(result.rows.map((row) => [row.month, Number(row.net_revenue)]));
  for (let i = 1; i <= 11; i++) {
    const key = year + '-' + String(i).padStart(2, '0');
    assert.equal(amounts.get(key), reference.periods[key].net_revenue, 'Revenue mismatch for ' + key);
  }
}

async function checkCustomers(account) {
  const year = reference.customers['2011-01:2011-12'];
  const throughNovember = reference.customers['2011-01:2011-11'];
  const repeat = await account('Repeat rate', 'analytics/query', {
    metric: 'repeat_customer_rate',
    start_date: '2011-01-01',
    end_date_exclusive: '2012-01-01',
  });
  assert.equal(repeat.status, 'success');
  assert.equal(repeat.matched_records, year.buyers);
  assert.ok(Math.abs(Number(repeat.value) - (100 * year.repeat_customers) / year.buyers) < 0.001);

  const ask = async (step, question) => {
    const reply = await account(step, 'chat', { question });
    assert.equal(reply.status, 'success');
    assert.equal(reply.selected_agent, 'customer');
    return reply.analytics;
  };
  const retention = await ask(
    'Retention',
    'Show customer retention rate from January to November 2011.',
  );
  const expected = (100 * throughNovember.retained_customers) / throughNovember.prior_customers;
  assert.equal(retention.metric_id, 'customer_retention_rate');
  assert.equal(retention.rows[0].matched_records, throughNovember.prior_customers);
  assert.ok(Math.abs(Number(retention.rows[0].customer_retention_rate) - expected) < 0.001);

  const rfm = await ask('RFM', 'Show RFM segments in 2011.');
  assert.deepEqual(rfm.dimensions, ['rfm_segment']);
  assert.deepEqual(
    Object.fromEntries(rfm.rows.map((row) => [row.rfm_segment, Number(row.unique_customers)])),
    year.segments,
  );
  const ranking = await ask('Customer ranking', 'Show the top five customers by net revenue in 2011.');
  assert.deepEqual(ranking.dimensions, ['customer']);
  assert.deepEqual(
    ranking.rows.map((row) => Number(row.customer_monetary_value)),
    year.rankings.customer_monetary_value.slice(0, 5),
  );
  console.log('Repeat rate, retention, RFM segments and top customer values matched the source data.');
}

async function check() {
  const account = await login('user_a');
  const second = await login('user_b');
  const health = await account('Health', 'health');
  assert.equal(health.status, 'healthy');
  if (production) assert.equal(health.environment, 'production', 'Wrong deployment');
  assert.equal((await account('Database schema', 'health/ready')).status, 'ready');
  const metrics = await account('Catalog', 'analytics/metrics');
  for (const id of [
    'net_revenue',
    'unique_customers',
    'repeat_customers',
    'repeat_customer_rate',
    'customer_retention_rate',
    'inactive_customers',
    'customer_recency',
    'purchase_frequency',
    'customer_monetary_value',
  ]) {
    assert.ok(
      metrics.some((m) => m.metric_id === id),
      'Missing metric ' + id,
    );
  }
  console.log('Both accounts signed in. Storage, health and ' + metrics.length + ' metrics available.');
  if (values.ready) return;

  const scalar = await account('Annual benchmark', 'analytics/query', {
    metric: 'net_revenue',
    start_date: '2011-01-01',
    end_date_exclusive: '2012-01-01',
  });
  assert.equal(Number(scalar.value), 9020933.034);
  const { id } = await account(
    'Create chat',
    'conversations',
    { title: 'Monthly revenue trends · integration check' },
    201,
  );
  const messages = 'conversations/' + id + '/messages';
  const ask = (step, question) => account(step, 'chat', { question, conversation_id: id });
  checkMonths(
    await ask('Monthly 2011', 'Show monthly net revenue from January to November 2011.'),
    2011,
  );
  checkMonths(await ask('Follow-up 2010', 'What about 2010?'), 2010);
  const history = await account('Saved chat', messages + '?limit=100');
  assert.equal(history.messages.length, 4);
  checkMonths(history.messages.at(-1).response_payload, 2010);
  await second('Other account', messages, undefined, 404);
  console.log('Annual benchmark, 22 monthly values, saved follow-up and account isolation passed.');

  if (values.customers) await checkCustomers(account);

  // Exercise free-form model planning outside the explicit ranking templates.
  if (values.model) {
    const ranking = await account('Model + ranking', 'chat', {
      question:
        'Rank products sold in the United Kingdom during 2011 by net revenue, showing the five highest.',
    });
    assert.equal(ranking.status, 'success');
    assert.equal(ranking.cache_hit, false, 'Cached answer cannot verify model availability');
    assert.equal(ranking.selected_agent, 'product');
    assert.equal(ranking.analytics.metric_id, 'net_revenue');
    assert.equal(ranking.analytics.rows.length, 5);
    assert.ok(
      ranking.planning_decision.plan.filters.some(
        (f) =>
          f.dimension === 'country' &&
          ['eq', 'in'].includes(f.operator) &&
          [f.value].flat().join() === 'United Kingdom',
      ),
      'Missing country filter',
    );
    console.log('Model-backed product ranking passed.');
  }
}

console.log('Checking ' + origin);
try {
  await check();
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
} finally {
  if (timings.length) console.table(timings);
}
