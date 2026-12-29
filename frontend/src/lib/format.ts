import type { AdvancedAnalyticsResponse, Cell, ChatResponse, Message, Row } from './types';

export function humanize(str: string) {
  if (str === 'rfm_segment') return 'RFM segment';
  return str.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase());
}

const pounds = new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP' });
const decimal = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 2 });
const monthLabel = new Intl.DateTimeFormat('en-GB', { month: 'short', timeZone: 'UTC' });
const monthYearLabel = new Intl.DateTimeFormat('en-GB', {
  month: 'short',
  year: '2-digit',
  timeZone: 'UTC',
});

export function formatValue(value: Cell, unit: string) {
  if (value === null || value === '') return '—';
  if (!Number.isFinite(Number(value))) return String(value);
  const n = Number(value);
  if (unit === 'GBP') return pounds.format(n);
  const amount = decimal.format(n);
  if (unit === 'days') return `${amount} ${amount === '1' ? 'day' : 'days'}`;
  if (unit === 'orders/customer') return `${amount} ${amount === '1' ? 'order' : 'orders'} per customer`;
  return amount + (unit === 'percent' ? '%' : '');
}

export function compact(value: number, unit: string) {
  const scale = Math.abs(value);
  const [divisor, suffix] = scale >= 1e6 ? [1e6, 'M'] : scale >= 1e3 ? [1e3, 'K'] : [1, ''];
  return (
    (unit === 'GBP' ? '£' : '') +
    Number((value / divisor).toFixed(2)) +
    suffix +
    (unit === 'percent' ? '%' : '')
  );
}

export function formatDate(
  date: string,
  style: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric' },
) {
  const d = new Date(date);
  return Number.isNaN(d.getTime()) ? date : d.toLocaleDateString('en-GB', { ...style, timeZone: 'UTC' });
}

export function shortMonth(value: string, year = false) {
  if (!/^\d{4}-\d\d(-\d\d)?$/.test(value)) return value;
  const time = Date.parse(value);
  return Number.isNaN(time) ? value : (year ? monthYearLabel : monthLabel).format(time);
}

export function asNumber(cell: Cell) {
  return cell == null || cell === '' || !Number.isFinite(Number(cell)) ? null : Number(cell);
}

/** Summarize complete segment sets only. A limited ranking has no total buyer count. */
export function segmentSummary(a: AdvancedAnalyticsResponse) {
  if (a.dimensions[0] !== 'rfm_segment' || a.has_more_rows || a.status !== 'success') return;
  const count = a.rows.reduce((sum, row) => sum + Number(row.unique_customers), 0);
  if (!Number.isFinite(count) || !count) return;
  const from = formatDate(a.start_date > a.source_start_date ? a.start_date : a.source_start_date);
  const last = new Date(Date.parse(a.end_date_exclusive) - 86400000).toISOString().slice(0, 10);
  const through = formatDate(last < a.source_end_date ? last : a.source_end_date);
  return `**${formatValue(count, '')} buyers** from ${from} to ${through}, grouped by recency, frequency and net spend.`;
}

/** Condense the server's automatic row preview, preserving its original text in the UI. */
export function monthlySummary(response: ChatResponse) {
  const a = response.analytics;
  if (
    response.status !== 'success' ||
    !a ||
    response.forecast ||
    a.has_more_rows ||
    a.dimensions.length !== 1 ||
    a.dimensions[0] !== 'month' ||
    a.rows.length < 2 ||
    !response.answer.includes('Additional returned rows are available') ||
    response.planning_decision?.plan?.limit
  )
    return;
  const points = a.rows.map((row) => ({ date: String(row.month), value: asNumber(row[a.metric_id]) }));
  if (points.some((p) => p.value === null || !/^\d{4}-\d\d$/.test(p.date))) return;
  const peak = points.reduce((p, n) => (n.value! > p.value! ? n : p));
  const when = formatDate(peak.date, { month: 'long', year: 'numeric' });
  const total = points.reduce((sum, p) => sum + p.value!, 0);
  const additive = [
    'net_revenue',
    'gross_sales',
    'return_value',
    'units_sold',
    'units_returned',
  ].includes(a.metric_id);
  const metric = humanize(a.metric_name.toLowerCase());
  const end = new Date(Date.parse(a.end_date_exclusive) - 86400000).toISOString();
  const range = formatDate(a.start_date) + ' to ' + formatDate(end);
  const start = additive
    ? metric + ' totalled ' + formatValue(total, a.unit) + ' from ' + range + '.'
    : metric + ' for ' + range + ' is shown by month.';
  return (
    start + ' The highest monthly value was ' + formatValue(peak.value, a.unit) + ' in ' + when + '.'
  );
}

export function tableData(
  analytics: AdvancedAnalyticsResponse,
  forecast?: ChatResponse['forecast'],
): { columns: string[]; rows: Row[] } {
  if (!forecast) return { columns: analytics.columns, rows: analytics.rows };
  const columns = ['month', 'actual_value', 'predicted_value'];
  const rows = [
    ...analytics.rows.map((row) => ({
      month: row.month,
      actual_value: row[analytics.metric_id],
      predicted_value: null,
    })),
    ...forecast.forecast.map((p) => ({
      month: p.period.slice(0, 7),
      actual_value: p.actual_value ?? null,
      predicted_value: p.predicted_value,
    })),
  ];
  return { columns, rows };
}

function csvCell(value: Cell) {
  let str = String(value ?? '');
  // Prevent spreadsheet formulas without changing legitimate negative numbers.
  if (typeof value === 'string' && /^\s*[=+\-@]/.test(str) && !/^[+-]?\d+(\.\d+)?$/.test(str))
    str = "'" + str;
  return '"' + str.replaceAll('"', '""') + '"';
}
export function resultsCsv(analytics: AdvancedAnalyticsResponse, forecast?: ChatResponse['forecast']) {
  const { columns, rows } = tableData(analytics, forecast);
  return [columns, ...rows.map((row) => columns.map((c) => row[c]))]
    .map((row) => row.map(csvCell).join(','))
    .join('\r\n');
}
export function download(filename: string, text: string, mime: string) {
  const url = URL.createObjectURL(new Blob([text], { type: mime }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function downloadCsv(analytics: AdvancedAnalyticsResponse, forecast?: ChatResponse['forecast']) {
  download(
    `${analytics.metric_id}-${analytics.start_date}.csv`,
    '\uFEFF' + resultsCsv(analytics, forecast),
    'text/csv;charset=utf-8',
  );
}
export function transcript(title: string, messages: Message[], live: boolean) {
  const lines = [title, live ? 'Online Retail II' : 'Demo · Online Retail II (local aggregates)'];
  for (const message of messages) {
    const r = message.response_payload;
    lines.push('', message.role === 'user' ? 'You' : 'Meridian', message.content);
    for (const item of r?.insights ?? []) lines.push(item.title, item.description);
    for (const item of r?.recommendations ?? []) lines.push(item.title, item.action, item.evidence);
    if (r?.analytics?.coverage_warning) lines.push(r.analytics.coverage_warning);
    if (r?.analytics?.has_more_rows) lines.push('Only a subset of rows was returned.');
    if (r?.forecast) lines.push(...r.forecast.warnings);
  }
  return lines.join('\n');
}
