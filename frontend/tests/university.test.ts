import assert from 'node:assert/strict';
import test from 'node:test';
import data from '../src/app/university/data.json';
import { answerCampus, type Campus } from '../src/lib/university';

const campus: Campus = {
  id: 1,
  name: 'Example University',
  state: 'XX',
  history: [
    [1200, 120, 0],
    [1250, 115, 40],
    [1300, 115, 50],
  ],
  forecast: [[1350, 117, 54]],
  test: [[9999, 9999, 9999]],
};
const ask = (q: string, metric = 0, year?: number) => answerCampus(campus, 2020, q, metric, year);

test('IPEDS panel is complete and the displayed test scores match held-out counts', () => {
  assert.equal(new Set(data.campuses.map((c) => c.id)).size, data.campuses.length);
  assert.equal(data.start, 2012);
  const total = [0, 0, 0],
    errors = [0, 0, 0],
    baseline = [0, 0, 0];
  for (const c of data.campuses) {
    assert.equal(c.history.length, 12);
    assert.equal(c.forecast.length, 5);
    assert.equal(c.test.length, 2);
    for (const row of [...c.history, ...c.forecast, ...c.test]) {
      assert.equal(row.length, 3);
      assert.ok(row.every((n) => n > 0 && Number.isInteger(n)));
    }
    c.test.forEach((row, i) =>
      row.forEach((prediction, j) => {
        const actual = c.history[10 + i][j];
        total[j] += actual;
        errors[j] += Math.abs(prediction - actual);
        baseline[j] += Math.abs(c.history[9][j] - actual);
      }),
    );
  }
  const wape = (values: number[]) => values.map((v, j) => Number(((100 * v) / total[j]).toFixed(3)));
  assert.deepEqual(data.scores, { model: wape(errors), baseline: wape(baseline) });
});

test('campus answers use reported values, the active measure and prior year', () => {
  const answer = ask('How many students in 2022?', 2);
  assert.equal(answer.metric, 0);
  assert.equal(answer.year, 2022);
  assert.match(answer.text, /Example University.*1,300 in 2022 \(reported\)/);
  const faculty = ask('What about faculty?', 0, 2020);
  assert.match(faculty.text, /full-time instructional faculty.*120 in 2020/);
  assert.equal(faculty.metric, 1);
  assert.match(ask('How about 2021?', 2).text, /non-instructional staff.*40 in 2021/);
  assert.match(ask('Latest enrollment').text, /1,300 in 2022/);
});

test('forecasts use only published future rows and are visually distinct from history', () => {
  assert.match(ask('Forecast faculty in 2023').text, /117 in 2023 \(forecast\)/);
  assert.equal(ask('Predict student enrollment').year, 2023);
  assert.match(ask('Compare enrollment in 2022 and 2023').text, /reported.*forecast/);
  assert.equal(ask('Forecast faculty in 2022').metric, undefined);
  assert.equal(ask('What about 2030?').year, undefined);
  assert.equal(ask('Students in 2019').year, undefined);
});

test('campus comparisons use the first year as denominator and handle zero', () => {
  assert.match(ask('How did staff change from 2021 to 2022?').text, /up 10 \(25.0%\)/);
  assert.match(ask('Compare faculty between 2020 and 2021').text, /down 5 \(4.2%\)/);
  assert.match(ask('Staff in 2020 vs 2021').text, /up 40\.$/);
  assert.match(ask('Faculty in 2021 and 2022').text, /unchanged/);
});

test('unavailable and ambiguous topics never fall through to a campus count', () => {
  for (const q of [
    '',
    'Show staff salaries in 2022',
    'Compare faculty and students',
    'Show full-time students',
    'How many part-time faculty in 2022?',
    'Students at Another University in 2022',
    'How many international students?',
    'Show faculty change',
    'Revenue in 2021',
    'Show staff for 2020, 2021 and 2022',
    'What about 2021/22?',
  ]) {
    assert.equal(ask(q).metric, undefined, q);
    assert.equal(ask(q).year, undefined, q);
  }
});
