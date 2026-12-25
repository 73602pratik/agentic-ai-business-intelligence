import type { AdvancedAnalyticsResponse, MetricInfo, MetricResult, Row } from '../types';
import dataset from './aggregates.json';

type Period = Pick<
  MetricResult,
  'start_date' | 'end_date_exclusive' | 'source_start_date' | 'source_end_date' | 'coverage_warning'
>;
type Summary = Omit<(typeof dataset.customers)['2011-01:2011-12'], 'segments' | 'rankings'> & {
  segments: Record<string, number>;
  rankings?: Record<string, number[]>;
};
const summaries: Record<string, Summary> = dataset.customers;

function metric(metric_id: string, unit: string, description: string): MetricInfo {
  const name = metric_id.replaceAll('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  return { metric_id, name, description, unit, domain: 'customer' };
}

const metrics = [
  metric(
    'repeat_customers',
    'customers',
    'Known buyers with at least two distinct sales invoices in the period.',
  ),
  metric(
    'repeat_customer_rate',
    'percent',
    'Percentage of known buyers with at least two distinct sales invoices in the period.',
  ),
  metric(
    'customer_retention_rate',
    'percent',
    'Percentage of known buyers from the same period one year earlier who bought again in the selected period.',
  ),
  metric(
    'inactive_customers',
    'customers',
    'Known buyers in the period whose last purchase was at least 90 days before the last covered day.',
  ),
  metric(
    'customer_recency',
    'days',
    'Average days since each known buyer’s last purchase as of the last covered day.',
  ),
  metric(
    'purchase_frequency',
    'orders/customer',
    'Average number of distinct sales invoices per known buyer.',
  ),
  metric(
    'customer_monetary_value',
    'GBP',
    'Average net revenue per known buyer, including cancellation credits.',
  ),
];
export const customerMetrics = Object.fromEntries(metrics.map((m) => [m.metric_id, m]));

const segmentInfo = metric(
  'unique_customers',
  'customers',
  'Buyers whose last purchase was at least 90 days before the last covered day are Inactive. Of the remaining buyers, those with two or more orders and at least £1,000 in net revenue are High value. Other repeat buyers are Repeat, and single-order buyers are One-time.',
);
const profileColumns: Record<string, string> = {
  customer_recency: 'recency',
  purchase_frequency: 'frequency',
  customer_monetary_value: 'monetary',
};

// The demo never executes SQL. Show how the warehouse can reproduce the same anonymous rows.
function referenceSql(metric: string, period: Period, ranked: boolean, limit?: number) {
  const start = `DATE '${period.start_date}'`;
  const end =
    period.end_date_exclusive > period.source_end_date
      ? `DATE_ADD(DATE '${period.source_end_date}', 1)`
      : `DATE '${period.end_date_exclusive}'`;
  if (metric === 'customer_retention_rate')
    return `WITH cohort AS (
  SELECT customer_key, MAX(CASE WHEN transaction_date >= ${start} THEN 1 ELSE 0 END) AS retained
  FROM workspace.retail_gold.fact_sales
  WHERE customer_key <> 'UNKNOWN' AND transaction_type = 'SALE'
    AND transaction_date >= ADD_MONTHS(${start}, -12)
    AND transaction_date < ${end}
  GROUP BY customer_key
  HAVING MIN(transaction_date) < ADD_MONTHS(${end}, -12)
)
SELECT 100.0 * AVG(retained) AS customer_retention_rate, COUNT(*) AS matched_records
FROM cohort`;
  const buyers = `WITH buyers AS (
  SELECT customer_key,
    DATEDIFF(DATE_SUB(${end}, 1), MAX(CASE WHEN transaction_type = 'SALE' THEN transaction_date END)) AS recency,
    COUNT(DISTINCT CASE WHEN transaction_type = 'SALE' THEN invoice_no END) AS frequency,
    SUM(signed_revenue) AS monetary
  FROM workspace.retail_gold.fact_sales
  WHERE customer_key <> 'UNKNOWN'
    AND transaction_date >= ${start} AND transaction_date < ${end}
  GROUP BY customer_key
  HAVING COUNT_IF(transaction_type = 'SALE') > 0
)
`;
  if (metric === 'unique_customers')
    return (
      buyers +
      `SELECT CASE
    WHEN recency >= 90 THEN 'Inactive'
    WHEN frequency >= 2 AND monetary >= 1000 THEN 'High value'
    WHEN frequency >= 2 THEN 'Repeat'
    ELSE 'One-time'
  END AS rfm_segment, COUNT(*) AS unique_customers, COUNT(*) AS matched_records
FROM buyers GROUP BY 1 ORDER BY 1`
    );
  const column = profileColumns[metric];
  if (ranked)
    return (
      buyers +
      `SELECT CONCAT('Rank ', ROW_NUMBER() OVER (ORDER BY ${column} DESC, customer_key)) AS customer,
  ${column} AS ${metric}, 1 AS matched_records
FROM buyers ORDER BY ${column} DESC, customer_key LIMIT ${limit}`
    );
  const expressions: Record<string, string> = {
    repeat_customers: 'COUNT_IF(frequency >= 2)',
    repeat_customer_rate: '100.0 * COUNT_IF(frequency >= 2) / NULLIF(COUNT(*), 0)',
    inactive_customers: 'COUNT_IF(recency >= 90)',
  };
  return (
    buyers +
    `SELECT ${expressions[metric] ?? `AVG(${column})`} AS ${metric}, COUNT(*) AS matched_records FROM buyers`
  );
}

export function profileResult(
  metric: string,
  key: string,
  period: Period,
  dimensions: string[],
  limit?: number,
): AdvancedAnalyticsResponse | undefined {
  const data = summaries[key];
  if (!data || dimensions.length > 1) return;
  const segments = metric === 'unique_customers' && dimensions[0] === 'rfm_segment';
  const ranked = dimensions[0] === 'customer';
  const retention = metric === 'customer_retention_rate';
  const info = segments ? segmentInfo : customerMetrics[metric];
  if (!segments && !Object.hasOwn(customerMetrics, metric)) return;
  const size = retention ? data.prior_customers : data.buyers;
  let rows: Row[];
  if (segments) {
    rows = Object.entries(data.segments).map(([rfm_segment, count]) => ({
      rfm_segment,
      unique_customers: count,
      matched_records: count,
    }));
  } else if (ranked) {
    const values = data.rankings?.[metric];
    if (!values || !limit || !Number.isInteger(limit) || limit < 1 || limit > values.length) return;
    rows = values.slice(0, limit).map((value, i) => ({
      customer: 'Rank ' + (i + 1),
      [metric]: value,
      matched_records: 1,
    }));
  } else {
    if (dimensions.length) return;
    const values: Record<string, number | null> = {
      repeat_customers: data.repeat_customers,
      repeat_customer_rate: data.buyers ? (100 * data.repeat_customers) / data.buyers : null,
      customer_retention_rate: data.prior_customers
        ? (100 * data.retained_customers) / data.prior_customers
        : null,
      inactive_customers: data.inactive_customers,
      customer_recency: data.customer_recency,
      purchase_frequency: data.purchase_frequency,
      customer_monetary_value: data.customer_monetary_value,
    };
    rows = [{ [metric]: values[metric], matched_records: size }];
  }
  let warning = period.coverage_warning;
  if (retention && !size)
    warning = 'Retention requires a complete period one year earlier. Try January to November 2011.';
  else if (retention && warning)
    warning = 'Data ends on 9 December 2011. Retention compares through 9 December in both years.';
  return {
    ...period,
    coverage_warning: warning,
    status: size ? 'success' : 'no_data',
    metric_id: metric,
    metric_name: info.name,
    description: info.description,
    unit: info.unit,
    dimensions,
    columns: [...dimensions, metric, 'matched_records'],
    rows,
    row_count: rows.length,
    result_limit: limit ?? (segments ? 100 : 1),
    has_more_rows: ranked && size > rows.length,
    execution_time_ms: 0,
    sql: size ? referenceSql(metric, period, ranked, limit) : '',
  };
}
