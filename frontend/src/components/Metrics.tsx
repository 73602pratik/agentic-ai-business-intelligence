'use client';

import { useEffect, useRef, useState } from 'react';
import { ChevronDown, CodeXml, LoaderCircle, MessageSquareText, Play } from 'lucide-react';
import { describeError, request } from '@/lib/api';
import { formatDate, formatValue, humanize } from '@/lib/format';
import { sampleMetric, sampleMetrics } from '@/lib/sample';
import type { AnalyticsResponse, MetricInfo } from '@/lib/types';
import { CopyButton } from './UI';
import { Warning } from './Result';
import styles from './Metrics.module.css';

type Props = { live: boolean; onAsk: (question: string) => void };
type Year = 2009 | 2010 | 2011;
const months = Array.from({ length: 12 }, (_, index) =>
  formatDate(new Date(Date.UTC(2011, index)).toISOString(), { month: 'long' }),
);

function matchedRecordsLabel(metric: MetricInfo, count: number) {
  const size = formatValue(count, '');
  if (metric.domain !== 'customer' || metric.metric_id === 'unique_customers')
    return `${size} matching ${count === 1 ? 'record' : 'records'}`;
  const period = metric.metric_id === 'customer_retention_rate' ? 'prior' : 'selected';
  return `${size} ${count === 1 ? 'buyer' : 'buyers'} in the ${period} period`;
}

export function Metrics({ live, onAsk }: Props) {
  return live ? (
    <LiveCatalog onAsk={onAsk} />
  ) : (
    <Picker live={false} metrics={sampleMetrics} onAsk={onAsk} />
  );
}

function LiveCatalog({ onAsk }: Pick<Props, 'onAsk'>) {
  const [metrics, setMetrics] = useState<MetricInfo[]>();
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    request<MetricInfo[]>('/api/v1/analytics/metrics', { signal })
      .then((items) => {
        if (signal.aborted) return;
        if (items.length) setMetrics(items);
        else setError('No metrics are available in this workspace.');
      })
      .catch((reason) => {
        if (!signal.aborted) setError(describeError(reason));
      });
    return () => controller.abort();
  }, [attempt]);

  if (error)
    return (
      <div className={styles.explorer}>
        <p role="alert" className={styles.error}>
          {error}
        </p>
        <button
          className={styles.action}
          onClick={() => {
            setError('');
            setAttempt((n) => n + 1);
          }}
        >
          Retry
        </button>
      </div>
    );
  if (!metrics)
    return (
      <p className="flex items-center gap-2 py-5 text-sm text-slate-500" role="status">
        <LoaderCircle size={16} className="motion-safe:animate-spin" />
        Loading metrics…
      </p>
    );
  return <Picker live metrics={metrics} onAsk={onAsk} />;
}

function Picker({ live, metrics, onAsk }: Props & { metrics: readonly MetricInfo[] }) {
  const [metricId, setMetricId] = useState('net_revenue');
  const [year, setYear] = useState<Year>(2011);
  const [chosenMonth, setMonth] = useState<number>();
  const month = year === 2009 ? 12 : chosenMonth;
  const metric = metrics.find((item) => item.metric_id === metricId) ?? metrics[0];

  return (
    <div className={styles.explorer}>
      <div>
        <label className={styles.field}>
          Metric
          <select value={metric.metric_id} onChange={(e) => setMetricId(e.target.value)}>
            {Array.from(new Set(metrics.map((item) => item.domain)), (domain) => (
              <optgroup key={domain} label={humanize(domain)}>
                {metrics
                  .filter((item) => item.domain === domain)
                  .map((item) => (
                    <option key={item.metric_id} value={item.metric_id}>
                      {item.name}
                    </option>
                  ))}
              </optgroup>
            ))}
          </select>
          <ChevronDown size={16} aria-hidden />
        </label>
        <p className="mt-2">{metric.description}</p>
      </div>

      <div className="grid grid-cols-[2fr_3fr] gap-3">
        <label className={styles.field}>
          Year
          <select value={year} onChange={(e) => setYear(Number(e.target.value) as Year)}>
            <option>2011</option>
            <option>2010</option>
            <option>2009</option>
          </select>
          <ChevronDown size={16} aria-hidden />
        </label>
        <label className={styles.field}>
          Period
          <select
            disabled={year === 2009}
            value={month ?? ''}
            onChange={(e) => setMonth(Number(e.target.value) || undefined)}
          >
            <option value="">Full year</option>
            {months.map((name, index) => (
              <option key={name} value={index + 1}>
                {name}
              </option>
            ))}
          </select>
          <ChevronDown size={16} aria-hidden />
        </label>
      </div>

      {/* A new selection must never show or receive the previous query's result. */}
      <Reading
        key={`${live}-${metric.metric_id}-${year}-${month}`}
        live={live}
        onAsk={onAsk}
        metric={metric}
        year={year}
        month={month}
      />
    </div>
  );
}

function Reading({
  live,
  onAsk,
  metric,
  year,
  month,
}: Props & {
  metric: MetricInfo;
  year: Year;
  month?: number;
}) {
  const [result, setResult] = useState(() =>
    live ? null : sampleMetric(metric.metric_id, year, month),
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);

  async function runQuery() {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    const { signal } = controller;
    setLoading(true);
    setError('');
    const date = (index: number) => new Date(Date.UTC(year, index, 1)).toISOString().slice(0, 10);
    try {
      const data = await request<AnalyticsResponse>('/api/v1/analytics/query', {
        method: 'POST',
        signal,
        body: JSON.stringify({
          metric: metric.metric_id,
          start_date: date(month ? month - 1 : 0),
          end_date_exclusive: date(month ?? 12),
        }),
      });
      if (!signal.aborted) setResult(data);
    } catch (reason) {
      if (!signal.aborted) setError(describeError(reason));
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }

  const period = month ? `${months[month - 1]} ${year}` : String(year);
  const question = `Show ${metric.name.toLowerCase()} for ${period}.`;
  return (
    <>
      <div aria-live="polite" aria-busy={loading}>
        {result && (
          <div className={styles.result}>
            <div className="flex flex-wrap justify-between gap-1">
              <span>{result.metric_name}</span>
              <span>{period}</span>
            </div>
            <p className={styles.value}>
              {result.status === 'no_data' ? 'No data' : formatValue(result.value, result.unit)}
            </p>
            {result.status === 'success' && <p>{matchedRecordsLabel(metric, result.matched_records)}</p>}
          </div>
        )}
        {result?.coverage_warning && <Warning text={result.coverage_warning} />}
        {error && <p className={styles.error}>{error}</p>}
        <p className={result || error ? 'mt-3' : ''}>
          {live ? 'Online Retail II' : 'Demo data'} ·{' '}
          {result
            ? `${formatDate(result.source_start_date)} – ${formatDate(result.source_end_date)}`
            : '1 Dec 2009 – 9 Dec 2011'}
        </p>
      </div>
      {result?.sql && (
        <details className={styles.query}>
          <summary>
            <CodeXml size={16} />
            View SQL
            <ChevronDown size={15} className="ml-auto" />
          </summary>
          {live && (
            <p className="mb-2">
              Requested period · {result.start_date} to {result.end_date_exclusive} (exclusive)
            </p>
          )}
          <div className="relative">
            <div className="absolute top-1 right-1 rounded-md bg-white">
              <CopyButton text={result.sql} label="Copy SQL" />
            </div>
            <pre className="sql">{result.sql}</pre>
          </div>
        </details>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <button
          type="button"
          className={styles.action}
          data-primary={!!result}
          onClick={() => onAsk(question)}
        >
          <MessageSquareText size={16} />
          Ask in chat
        </button>
        {live && !result && (
          <button
            type="button"
            className={styles.action}
            data-primary
            disabled={loading}
            onClick={runQuery}
          >
            {loading ? (
              <LoaderCircle size={16} className="motion-safe:animate-spin" />
            ) : (
              <Play size={14} />
            )}
            {loading ? 'Running…' : error ? 'Retry' : 'Run query'}
          </button>
        )}
      </div>
    </>
  );
}
