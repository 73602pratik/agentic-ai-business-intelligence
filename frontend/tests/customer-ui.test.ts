import assert from 'node:assert/strict';
import test from 'node:test';
import { suggestions, welcomeExamples } from '../src/lib/conversations';
import { formatValue, humanize } from '../src/lib/format';
import { sampleAnswer } from '../src/lib/sample';

test('customer values retain their units, including zero and singular values', () => {
  assert.equal(humanize('rfm_segment'), 'RFM segment');
  assert.equal(formatValue('0', 'days'), '0 days');
  assert.equal(formatValue(1, 'days'), '1 day');
  assert.equal(formatValue(1, 'orders/customer'), '1 order per customer');
  assert.equal(formatValue('3.145', 'orders/customer'), '3.15 orders per customer');
  assert.equal(formatValue(null, 'percent'), '—');
  assert.equal(formatValue(0, 'percent'), '0%');
});

test('customer starter and follow-ups produce distinct customer analyses', async () => {
  const starter = welcomeExamples.find(([title]) => title === 'Customer segments');
  assert.ok(starter);
  const segments = await sampleAnswer(starter[1]);
  assert.deepEqual(segments.analytics?.dimensions, ['rfm_segment']);
  assert.match(segments.answer, /4,219 buyers/);
  assert.match(segments.answer, /9 Dec 2011/);
  const prompts = suggestions(segments);
  const replies = await Promise.all(prompts.map(({ question }) => sampleAnswer(question, segments)));
  assert.deepEqual(
    replies.map((r) => r.analytics?.metric_id),
    ['repeat_customer_rate', 'customer_retention_rate', 'customer_monetary_value'],
  );
  for (const reply of replies) {
    assert.equal(reply.status, 'success', reply.question);
    assert.equal(reply.selected_agent, 'customer');
    assert.ok(!suggestions(reply).some(({ question }) => question === reply.question));
  }
});
