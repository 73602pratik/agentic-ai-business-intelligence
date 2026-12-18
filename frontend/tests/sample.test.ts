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
  assert.equal(sampleMetrics.length, 9);
  assert.throws(() => sampleMetric('net_profit', 2011));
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
