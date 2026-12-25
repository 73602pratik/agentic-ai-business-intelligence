import assert from 'node:assert/strict';
import test from 'node:test';
import { sampleAnswer, sampleMetric, sampleMetrics, monthlyRevenue } from '../src/lib/sample';
import { formatValue, resultsCsv, tableData } from '../src/lib/format';
import { examples } from '../src/lib/conversations';

test('historical amounts match the backend benchmark and rates are already percentages', () => {
  assert.equal(sampleMetric('net_revenue', 2010).value, 9247284.544);
  assert.equal(sampleMetric('net_revenue', 2011).value, 9020933.034);
  assert.equal(monthlyRevenue(2011)[10], 1461756.25);
  assert.equal(formatValue('3.14159', 'percent'), '3.14%');
  assert.equal(formatValue(null, 'GBP'), '—');
  assert.equal(sampleMetrics.length, 16);
  assert.throws(() => sampleMetric('net_profit', 2011));
});

test('customer metrics in chat and explorer use the same buyer population', async () => {
  for (const metric of sampleMetrics.filter((item) => item.domain === 'customer')) {
    const result = sampleMetric(metric.metric_id, 2011);
    const reply = await sampleAnswer('Show ' + metric.name + ' for 2011.');
    assert.equal(reply.status, 'success', metric.name);
    assert.equal(reply.analytics?.metric_id, metric.metric_id);
    assert.equal(reply.analytics?.rows[0][metric.metric_id], result.value);
    assert.equal(reply.analytics?.rows[0].matched_records, result.matched_records);
  }
  assert.equal(sampleMetric('repeat_customers', 2011).value, 2717);
  assert.equal(sampleMetric('inactive_customers', 2011).value, 1330);
  assert.equal(formatValue(sampleMetric('repeat_customer_rate', 2011).value, 'percent'), '64.4%');
  const retention = sampleMetric('customer_retention_rate', 2011);
  assert.equal(retention.matched_records, 4199);
  assert.equal(formatValue(retention.value, 'percent'), '62.92%');
  assert.equal(sampleMetric('customer_retention_rate', 2010).value, null);
  assert.equal(sampleMetric('customer_retention_rate', 2010, 12).status, 'success');
});

test('RFM accounts for every buyer once and preserves a year follow-up', async () => {
  const segments = await sampleAnswer('Show RFM segments in 2011.');
  const earlier = await sampleAnswer('What about 2010?', segments);
  for (const [year, response] of [
    [2011, segments],
    [2010, earlier],
  ] as const) {
    assert.deepEqual(response.analytics?.dimensions, ['rfm_segment']);
    assert.equal(
      response.analytics?.rows.reduce((sum, row) => sum + Number(row.unique_customers), 0),
      sampleMetric('unique_customers', year).value,
    );
  }
  const ranking = await sampleAnswer('Show top 3 customers by purchase frequency in 2011.');
  assert.deepEqual(
    ranking.analytics?.rows.map((row) => row.purchase_frequency),
    [188, 174, 118],
  );
  assert.ok(ranking.analytics?.rows.every((row) => !/^\d{5}$/.test(String(row.customer))));
});

test('demo does not drop filters or replace unsupported customer questions with counts', async () => {
  for (const question of [
    'Show customer retention rate in France in 2011.',
    'Show monthly repeat customers in 2011.',
    'Show RFM segments from May to September 2011.',
    'How many customers were inactive for 30 days in 2011?',
    'Show top 11 customers by net revenue in 2011.',
    'Show customer lifetime value in 2011.',
  ])
    assert.equal((await sampleAnswer(question)).status, 'unsupported', question);
});

test('all starter conversations yield genuine analytics', async () => {
  for (const [, question] of examples) {
    const reply = await sampleAnswer(question);
    assert.equal(reply.status, 'success', question);
    assert.ok(reply.analytics?.rows.length);
  }
});

test('context, incomplete periods, unavailable metrics and unsupported dates', async () => {
  const first = await sampleAnswer(examples[0][1]);
  assert.equal(first.analytics?.rows.length, 11);
  assert.equal(first.analytics?.end_date_exclusive, '2011-12-01');
  assert.equal((await sampleAnswer('What about 2010?', first)).analytics?.start_date, '2010-01-01');
  assert.ok((await sampleAnswer('Show revenue in 2011')).analytics?.coverage_warning);
  assert.equal((await sampleAnswer('Show profit in 2011', first)).status, 'unsupported');
  assert.equal((await sampleAnswer('Show revenue in 2024')).status, 'no_data');
  assert.equal(
    (await sampleAnswer('Break it down by country', first)).analytics?.rows[0].country,
    'United Kingdom',
  );
});

test('forecast steps are separate from actuals in chart exports', async () => {
  const { analytics, forecast } = await sampleAnswer('Forecast net revenue for 3 months');
  assert.ok(analytics && forecast);
  assert.equal(forecast.validation_scores.length, 5);
  assert.equal(forecast.test_predictions.length, 3);
  const { rows } = tableData(analytics, forecast);
  assert.equal(rows.length, 27);
  assert.equal(rows.at(-1)?.actual_value, null);
  assert.equal(rows.at(-1)?.month, '2012-02');
  assert.equal((await sampleAnswer('Forecast net revenue for 4 months')).status, 'unsupported');
});

test('CSV preserves signed amounts and neutralizes formulas in dimensions', async () => {
  const { analytics } = await sampleAnswer('Show revenue in 2010');
  assert.ok(analytics);
  const csv = resultsCsv({
    ...analytics,
    columns: ['name', 'amount'],
    rows: [
      { name: '=1+1', amount: '-10.13' },
      { name: 'a,"b', amount: null },
    ],
  });
  assert.ok(csv.includes(`"'=1+1","-10.13"`));
  assert.ok(csv.includes('"a,""b",""'));
});
