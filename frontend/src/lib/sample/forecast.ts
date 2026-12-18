import type { ForecastResult, Row } from '../types';

// Mirror the backend's chronological 18/3/3 split. Evaluation never sees the
// incomplete December, and the last three months play no part in model choice.
const mean = (a: number[]) => a.reduce((sum, n) => sum + n, 0) / a.length;
const repeat = (value: number) => [value, value, value];

function predictions(values: number[]) {
  const history = [...values];
  for (let i = 0; i < 3; i++) history.push(mean(history.slice(-3)));
  const center = (values.length - 1) / 2;
  const slope =
    mean(values.map((v, i) => v * (i - center))) / mean(values.map((_, i) => (i - center) ** 2));
  return {
    naive: repeat(values.at(-1)!),
    moving_average: history.slice(-3),
    seasonal_naive: values.slice(-12, -9),
    linear_regression: [1, 2, 3].map((step) => mean(values) + slope * (center + step)),
    exponential_smoothing: repeat(values.reduce((level, v) => 0.7 * level + 0.3 * v)),
  };
}

type Model = keyof ReturnType<typeof predictions>;
function score(model: Model, actual: number[], predicted: number[]) {
  const errors = actual.map((n, i) => n - predicted[i]);
  return { model, mae: mean(errors.map(Math.abs)), rmse: Math.sqrt(mean(errors.map((e) => e * e))) };
}

export function forecast(metric: string, rows: Row[], horizon: number): ForecastResult {
  const values = rows.map((row) => Number(row[metric]));
  const validation = predictions(values.slice(0, 18));
  const scores = (Object.keys(validation) as Model[])
    .map((model) => score(model, values.slice(18, 21), validation[model]))
    .sort((a, b) => a.mae - b.mae || a.rmse - b.rmse);
  const best = scores[0].model;
  const test = predictions(values.slice(0, 21))[best];
  const next = predictions(values)[best];
  return {
    status: 'success',
    metric_id: metric,
    unit: 'GBP',
    selected_model: best,
    history_end_exclusive: '2011-12-01',
    history_months: 24,
    training_months: 18,
    validation_months: 3,
    test_months: 3,
    horizon_months: horizon,
    validation_scores: scores,
    test_score: score(best, values.slice(21), test),
    test_predictions: test.map((n, i) => ({
      period: rows[i + 21].month + '-01',
      predicted_value: n.toFixed(2),
      actual_value: values[i + 21],
    })),
    forecast: next.slice(0, horizon).map((n, i) => ({
      period: ['2011-12-01', '2012-01-01', '2012-02-01'][i],
      predicted_value: n.toFixed(2),
      actual_value: null,
    })),
    warnings: [
      'These estimates start after November 2011, the last complete month in this dataset.',
      'Only three months were available for validation. Review test errors before using these estimates.',
    ],
  };
}
