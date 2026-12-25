import type { AnalyticsResponse, MetricInfo, MetricResult } from '../types';
import { customerMetrics, profileResult } from './customers';
import dataset from './aggregates.json';

export { customerMetrics };

type Aggregate = (typeof dataset.periods)['2010'];
type Breakdown = (typeof dataset.groups)['2010-01:2010-12'];
export const periods: Record<string, Aggregate> = dataset.periods;
export const groups: Record<string, Breakdown> = dataset.groups;
const orders = "COUNT(DISTINCT CASE WHEN f.transaction_type = 'SALE' THEN f.invoice_no END)";

interface Definition {
  name: string;
  unit: string;
  description: string;
  expression: string;
  value: (row: Aggregate) => number | null;
  pattern: RegExp;
}

export const definitions: Record<string, Definition> = {
  return_value_rate: {
    name: 'Return Value Rate',
    unit: 'percent',
    pattern: /(?:return|cancellation).*?(?:rate|percent)/,
    description: 'Cancellation credits as a percentage of gross sales.',
    expression: '100.0 * SUM(f.return_value) / NULLIF(SUM(f.gross_sales), 0)',
    value: (r) => (r.gross_sales ? (100 * (r.gross_sales - r.net_revenue)) / r.gross_sales : null),
  },
  units_returned: {
    name: 'Units Credited',
    unit: 'units',
    pattern: /units (?:credited|returned)|(?:returned|credited) units/,
    description: 'Absolute quantity associated with cancellation credits.',
    expression: 'SUM(f.units_returned)',
    value: (r) => r.units_returned,
  },
  return_value: {
    name: 'Cancellation Credit Value',
    unit: 'GBP',
    pattern: /cancellation|returns?\b|credits?\b/,
    description: 'Total value of eligible cancellation credits.',
    expression: 'SUM(f.return_value)',
    value: (r) => Number((r.gross_sales - r.net_revenue).toFixed(4)),
  },
  average_order_value: {
    name: 'Average Order Value',
    unit: 'GBP',
    pattern: /\baov\b|average (?:order|basket)/,
    description: 'Gross sales divided by distinct eligible sales invoices.',
    expression: `SUM(f.gross_sales) / NULLIF(${orders}, 0)`,
    value: (r) => (r.total_orders ? r.gross_sales / r.total_orders : null),
  },
  total_orders: {
    name: 'Total Orders',
    unit: 'orders',
    pattern: /\borders?\b|invoices?/,
    description: 'Distinct invoices with eligible positive sales.',
    expression: orders,
    value: (r) => r.total_orders,
  },
  unique_customers: {
    name: 'Unique Purchasing Customers',
    unit: 'customers',
    pattern: /\b(?:customers?|buyers?)\b/,
    description: 'Distinct known customers who made eligible positive purchases.',
    expression:
      "COUNT(DISTINCT CASE WHEN f.transaction_type = 'SALE' AND f.customer_key <> 'UNKNOWN' THEN f.customer_key END)",
    value: (r) => r.unique_customers,
  },
  units_sold: {
    name: 'Units Sold',
    unit: 'units',
    pattern: /\bunits\b|quantity sold|sales volume/,
    description: 'Total positive quantity from eligible sales lines.',
    expression: 'SUM(f.units_sold)',
    value: (r) => r.units_sold,
  },
  gross_sales: {
    name: 'Gross Sales',
    unit: 'GBP',
    pattern: /\bgross\b/,
    description: 'Total positive sales before cancellation credits.',
    expression: 'SUM(f.gross_sales)',
    value: (r) => r.gross_sales,
  },
  net_revenue: {
    name: 'Net Revenue',
    unit: 'GBP',
    pattern: /\brevenue\b|\bsales\b/,
    description: 'Eligible gross sales minus cancellation credits.',
    expression: 'SUM(f.signed_revenue)',
    value: (r) => r.net_revenue,
  },
};

export const sampleMetrics: MetricInfo[] = Object.entries(definitions)
  .reverse()
  .map(([metric_id, { name, description, unit }]) => ({
    metric_id,
    name,
    description,
    unit,
    domain: metric_id === 'unique_customers' ? 'customer' : 'sales',
  }))
  .concat(Object.values(customerMetrics));

export const monthKey = (year: number, month: number) => `${year}-${String(month).padStart(2, '0')}`;
export const nextMonth = (key: string) =>
  new Date(Date.UTC(+key.slice(0, 4), +key.slice(5), 1)).toISOString().slice(0, 10);

export function monthlyRevenue(year: 2010 | 2011): number[] {
  return Array.from({ length: 12 }, (_, i) => periods[monthKey(year, i + 1)].net_revenue);
}

function samplePeriod(first: string, last: string) {
  return {
    start_date: first + '-01',
    end_date_exclusive: nextMonth(last),
    source_start_date: '2009-12-01',
    source_end_date: '2011-12-09',
    coverage_warning:
      last === '2011-12'
        ? 'December 2011 includes only 1–9 December. Full-period comparisons may be misleading.'
        : null,
  };
}

export function customerResult(
  metric: string,
  first: string,
  last: string,
  dimensions: string[] = [],
  limit?: number,
) {
  return profileResult(metric, first + ':' + last, samplePeriod(first, last), dimensions, limit);
}

const labels: Record<string, string> = {
  month: 'd.year_month',
  quarter: 'd.quarter',
  year: 'd.year',
  country: 'g.country_name',
  product: 'p.stock_code',
  product_description: 'p.description',
};

// A reference query for the live warehouse. The demo only reads local aggregates.
export function metadata(
  metric: string,
  first: string,
  last: string,
  dimensions: string[] = [],
  limit?: number,
): MetricResult {
  const { name, description, unit, expression } = definitions[metric];
  const period = samplePeriod(first, last);
  const isRank = dimensions.includes('country') || dimensions.includes('product');
  const join = dimensions.includes('product')
    ? 'dim_product p ON f.product_key = p.product_key'
    : dimensions.includes('country')
      ? 'dim_country g ON f.country_key = g.country_key'
      : 'dim_date d ON f.date_key = d.date_key';
  const sql = [
    '-- Equivalent warehouse query for the sample data',
    'SELECT',
    ...dimensions.map((d) => `  ${labels[d]} AS ${d},`),
    `  ${expression} AS ${metric},`,
    '  COUNT(*) AS matched_records',
    'FROM workspace.retail_gold.fact_sales f',
    dimensions.length && `JOIN workspace.retail_gold.${join}`,
    `WHERE f.transaction_date >= DATE '${period.start_date}'`,
    `  AND f.transaction_date < DATE '${period.end_date_exclusive}'`,
    dimensions.length && `GROUP BY ${dimensions.map((d) => labels[d]).join(', ')}`,
    dimensions.length && `ORDER BY ${isRank ? metric + ' DESC, ' : ''}${dimensions.join(', ')}`,
    limit && `LIMIT ${limit}`,
  ]
    .filter(Boolean)
    .join('\n');
  return {
    status: 'success',
    metric_id: metric,
    metric_name: name,
    description,
    unit,
    sql,
    ...period,
  };
}

export function sampleMetric(
  metricId: string,
  year: 2009 | 2010 | 2011,
  month?: number,
): AnalyticsResponse {
  const aggregate = periods[month === undefined ? String(year) : monthKey(year, month)];
  const first = monthKey(year, month ?? 1);
  const last = monthKey(year, month ?? 12);
  if (Object.hasOwn(customerMetrics, metricId)) {
    const result = customerResult(metricId, first, last);
    if (result)
      return {
        ...result,
        value: result.rows[0][metricId],
        matched_records: Number(result.rows[0].matched_records),
      };
  }
  if (!Object.hasOwn(definitions, metricId) || !aggregate || (year === 2009 && month !== 12)) {
    throw new RangeError('Metric or period unavailable for this sample.');
  }
  return {
    ...metadata(metricId, first, last),
    value: definitions[metricId].value(aggregate),
    matched_records: aggregate.matched_records,
  };
}
