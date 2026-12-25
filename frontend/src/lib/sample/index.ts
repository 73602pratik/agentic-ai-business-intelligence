import { compact, formatValue, segmentSummary } from '../format';
import type { AdvancedAnalyticsResponse, ChatResponse, Row } from '../types';
import { forecast } from './forecast';
import {
  customerMetrics,
  customerResult,
  definitions,
  groups,
  metadata,
  monthKey,
  periods,
} from './metrics';
export { monthlyRevenue, sampleMetric, sampleMetrics } from './metrics';

const months = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];
const timeline = Object.keys(periods)
  .filter((t) => /^\d{4}-\d\d$/.test(t))
  .sort();
const monthName = (date: string) => months[Number(date.slice(5, 7)) - 1];
const words = [
  'zero',
  'one',
  'two',
  'three',
  'four',
  'five',
  'six',
  'seven',
  'eight',
  'nine',
  'ten',
  'eleven',
  'twelve',
];
const countries = [
  ...new Set(Object.values(groups).flatMap((g) => g.country.map((r) => r.country.toLowerCase()))),
];

function interval(query: string, previous?: AdvancedAnalyticsResponse | null) {
  const years = query.match(/\b\d{4}\b/g) ?? [];
  const named = [...query.matchAll(/\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b/g)].map(
    (m) => months.findIndex((name) => name.toLowerCase().startsWith(m[1])) + 1,
  );
  const quarter = Number(query.match(/\bq([1-4])\b/)?.[1]);
  const year = Number(years[0] ?? previous?.start_date.slice(0, 4) ?? '2011');
  if (quarter) return [monthKey(year, quarter * 3 - 2), monthKey(year, quarter * 3)];
  if (named.length)
    return [monthKey(year, named[0]), monthKey(Number(years.at(-1) ?? year), named.at(-1)!)];
  if (
    previous &&
    (!years.length || (years.length === 1 && /what about|how about|same period/.test(query)))
  ) {
    const last = new Date(Date.parse(previous.end_date_exclusive) - 86400000);
    if (years.length && previous.start_date.startsWith(String(last.getUTCFullYear()))) {
      return [monthKey(year, +previous.start_date.slice(5, 7)), monthKey(year, last.getUTCMonth() + 1)];
    }
    return [previous.start_date.slice(0, 7), last.toISOString().slice(0, 7)];
  }
  return [monthKey(year, 1), monthKey(Number(years.at(-1) ?? year), 12)];
}

function total(metric: string, first: string, last: string) {
  const q = Number(last.slice(5)) / 3;
  const key =
    first === last
      ? first
      : Number.isInteger(q) &&
          Number(first.slice(5)) === q * 3 - 2 &&
          first.slice(0, 4) === last.slice(0, 4)
        ? first.slice(0, 4) + '-Q' + q
        : first + ':' + last;
  if (periods[key]) return periods[key];
  // Arbitrary intervals are possible only for additive measures.
  if (
    ![
      'net_revenue',
      'gross_sales',
      'return_value',
      'units_sold',
      'units_returned',
      'return_value_rate',
    ].includes(metric)
  )
    return;
  const rows = timeline.filter((t) => t >= first && t <= last).map((t) => periods[t]);
  const sum = (column: keyof (typeof rows)[number]) =>
    Number(rows.reduce((n, r) => n + r[column], 0).toFixed(4));
  return {
    matched_records: sum('matched_records'),
    net_revenue: sum('net_revenue'),
    gross_sales: sum('gross_sales'),
    units_sold: sum('units_sold'),
    units_returned: sum('units_returned'),
    total_orders: NaN,
    unique_customers: NaN,
  };
}

function describe(first: string, last: string) {
  const from = monthName(first);
  const to = monthName(last);
  const year = last.slice(0, 4);
  if (first === last) return `in ${to} ${year}`;
  if (year !== first.slice(0, 4)) return `from ${from} ${first.slice(0, 4)} to ${to} ${year}`;
  if (from === 'January' && to === 'December') return `in ${year}`;
  return `from ${from} to ${to} ${year}`;
}

const customerMeasures: Record<string, string> = {
  'repeat buyers': 'repeat_customers',
  'how many repeat customers did we have': 'repeat_customers',
  'how many repeat customers purchased': 'repeat_customers',
  'how many customers purchased more than once': 'repeat_customers',
  'repeat purchase rate': 'repeat_customer_rate',
  'repeat buyer rate': 'repeat_customer_rate',
  'what percentage of customers purchased more than once': 'repeat_customer_rate',
  'what percentage of customers purchased repeatedly': 'repeat_customer_rate',
  'what percentage of customers purchase repeatedly': 'repeat_customer_rate',
  'customer retention': 'customer_retention_rate',
  'retention rate': 'customer_retention_rate',
  'how many customers were inactive': 'inactive_customers',
  'how many customers were inactive for at least 90 days': 'inactive_customers',
  'how many customers were inactive for 90 days': 'inactive_customers',
  'how many customers were inactive for 90 or more days': 'inactive_customers',
  'inactive buyers': 'inactive_customers',
  'inactive customer count': 'inactive_customers',
  'average days since last purchase': 'customer_recency',
  'average customer recency': 'customer_recency',
  'average purchase frequency': 'purchase_frequency',
  'average customer monetary value': 'customer_monetary_value',
  'average net revenue per customer': 'customer_monetary_value',
  'orders per customer': 'purchase_frequency',
  'net revenue per customer': 'customer_monetary_value',
};

const monthPattern = '(?:' + months.join('|') + ')';
const reportingPeriod = new RegExp(
  ` (?:(?:in|for|from) )?(?:(?:${monthPattern}(?: to ${monthPattern})?|q[1-4]) )?\\d{4}$`,
  'i',
);

// Only accept a complete supported question. A filtered subset cannot be
// reconstructed from the published buyer aggregates.
function customerPlan(text: string, prior?: AdvancedAnalyticsResponse | null) {
  if (
    prior &&
    (customerMetrics[prior.metric_id] || prior.dimensions.includes('rfm_segment')) &&
    /^(?:what|how) about \d{4}$/.test(text)
  ) {
    return {
      metric: prior.metric_id,
      dimensions: prior.dimensions,
      limit: prior.dimensions[0] === 'customer' ? prior.result_limit : undefined,
    };
  }
  const scope = text
    .replace(/^(?:show(?: me)?|list|what was|what were|what is) (?:our |the )?/, '')
    .replace(reportingPeriod, '');
  if (
    /^(?:rfm (?:segments|segmentation|analysis)|customer segments?(?: by rfm)?|customer segmentation|customers by rfm segment)$/.test(
      scope,
    )
  )
    return { metric: 'unique_customers', dimensions: ['rfm_segment'] };
  const ranking = scope.match(
    /^(?:top (\d+) customers by|which (\d+) customers generated the (?:highest|most)) (net revenue|revenue|monetary value|purchase frequency|recency)$/,
  );
  if (ranking) {
    const limit = Number(ranking[1] || ranking[2]);
    if (limit < 1 || limit > 10) return;
    const metric =
      ranking[3] === 'recency'
        ? 'customer_recency'
        : ranking[3] === 'purchase frequency'
          ? 'purchase_frequency'
          : 'customer_monetary_value';
    return { metric, dimensions: ['customer'], limit };
  }
  const metric =
    Object.values(customerMetrics).find((m) => m.name.toLowerCase() === scope)?.metric_id ??
    customerMeasures[scope];
  if (metric && Object.hasOwn(customerMetrics, metric)) return { metric, dimensions: [] };
}

/** Deterministic sample prompts only. Unrecognised requests never call a live service. */
export async function sampleAnswer(question: string, previous?: ChatResponse): Promise<ChatResponse> {
  const q = question
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/\b[a-z]+\b/g, (w) => (words.includes(w) ? String(words.indexOf(w)) : w));
  const prior = previous?.forecast ? undefined : previous?.analytics;
  const predict = /\b(?:forecast|predict|project)/.test(q);
  const reject = (answer: string, status: ChatResponse['status'] = 'unsupported'): ChatResponse => ({
    status,
    question,
    answer,
    selected_agent: predict ? 'forecast' : 'unsupported',
    routing_reason: 'This request is outside the local sample.',
    planning_decision: { status: status === 'clarification' ? status : 'unsupported', message: answer },
  });
  const limited = () =>
    reject(
      'The sample supports monthly trends, totals, customer segments and selected rankings. Try “Show RFM segments in 2011” or connect to the live service for other questions.',
    );
  const text = q
    .trim()
    .replace(/[?.]+$/, '')
    .replace(/\s+/g, ' ');
  const customer = customerPlan(text, prior);
  if (customer) {
    const [first, last] = interval(text, /^(?:what|how) about /.test(text) ? prior : undefined);
    if (!timeline.includes(first) || !timeline.includes(last) || first > last)
      return reject('Choose a period between December 2009 and 9 December 2011.', 'no_data');
    const { metric, dimensions, limit } = customer;
    const analytics = customerResult(metric, first, last, dimensions, limit);
    if (!analytics) return limited();
    const range = describe(first, last);
    const { status, rows, unit, metric_name } = analytics;
    let answer: string;
    if (status === 'no_data')
      answer = 'No comparable group of buyers is available from the same period one year earlier.';
    else if (dimensions[0] === 'rfm_segment')
      answer = segmentSummary(analytics) ?? `Customer segments ${range}.`;
    else if (dimensions[0] === 'customer')
      answer = `Top ${rows.length} customers by ${metric_name.toLowerCase()} ${range}. The demo shows anonymous ranks only.`;
    else if (metric === 'customer_retention_rate')
      answer = `${formatValue(rows[0][metric], unit)} of the ${formatValue(rows[0].matched_records, '')} buyers from the same period one year earlier purchased again ${range}.`;
    else answer = `${metric_name} ${range} was ${formatValue(rows[0][metric], unit)}.`;
    return {
      status,
      question,
      answer,
      analytics,
      selected_agent: 'customer',
      routing_reason: 'Local Online Retail II sample · Customer analytics.',
      planning_decision: {
        status: 'query',
        plan: {
          metric,
          dimensions,
          start_date: analytics.start_date,
          end_date_exclusive: analytics.end_date_exclusive,
          ...(dimensions[0] === 'customer' && { order_by: metric, order_direction: 'desc', limit }),
        },
      },
    };
  }
  if (
    /\b(?:rfm|segment\w*|inactive|repeat\w*|frequency|recency|monetary|per customer|more than once|last purchase|lifetime)\b/.test(
      q,
    ) ||
    /\b(profit|margin|expense|cost|inventory|stock|today|current|hire|employees|retention|churn|why|week|daily|yesterday|this year|last year|bottom|lowest|share|median|region|continent|growth rate)\w*\b/.test(
      q,
    ) ||
    /(?:top|rank|best|\d+|which).*?(?:customers|buyers)|by customer\b|\buk\b|united states/.test(q) ||
    countries.some((name) => q.includes(name))
  )
    return limited();

  const ranked = /\bproducts?\b/.test(q) ? 'product' : /\bcountr(?:y|ies)\b/.test(q) ? 'country' : '';
  const explicit = Object.keys(definitions).find((id) => definitions[id].pattern.test(q));
  const follow =
    /what about|how about|instead|break|same|compare|trend|monthly|quarterly|show it/.test(q) ||
    (!explicit && /\b20\d\d\b/.test(q));
  const inherited = prior && (follow || ranked || predict) ? prior.metric_id : undefined;
  const metric = explicit ?? inherited ?? (ranked || predict ? 'net_revenue' : '');
  if (!Object.hasOwn(definitions, metric))
    return reject(
      'Which metric would you like to explore? Try net revenue, gross sales or unique customers in 2011.',
      'clarification',
    );
  const { name, value, unit } = definitions[metric];
  const horizon = Number(q.match(/(\d+)\s+months?\b/)?.[1] ?? 3);
  if (
    predict &&
    (ranked ||
      /year|week|\b20\d\d\b/.test(q) ||
      !['gross_sales', 'net_revenue'].includes(metric) ||
      horizon < 1 ||
      horizon > 3)
  )
    return reject(
      'Try forecasting overall net revenue or gross sales for 1–3 months after November 2011.',
    );

  const [first, last] = predict
    ? ['2009-12', '2011-11']
    : interval(q, follow || ranked ? prior : undefined);
  if (!timeline.includes(first) || !timeline.includes(last) || first > last)
    return reject(
      'The sample covers December 2009 to 9 December 2011. Try a month in 2010 or 2011.',
      'no_data',
    );
  const range = describe(first, last);
  const by = predict
    ? 'month'
    : ranked ||
      (/\bmonths?\b|monthly|trend/.test(q)
        ? 'month'
        : /quarterly|by quarter/.test(q)
          ? 'quarter'
          : /annual|yearly|by year/.test(q)
            ? 'year'
            : follow &&
                !/\b(?:total|q[1-4])\b/.test(q) &&
                !['customer', 'rfm_segment'].includes(prior?.dimensions[0] ?? '')
              ? prior?.dimensions.at(-1)
              : '');
  const rows: Row[] = [];
  const dimensions = by ? [by] : [];
  const insights: ChatResponse['insights'] = [];
  const recommendations: ChatResponse['recommendations'] = [];
  let limit: number | undefined;
  let answer: string;
  if (by === 'country' || by === 'product') {
    const group = groups[first + ':' + last];
    if (!group || (by === 'product' && !['net_revenue', 'gross_sales', 'units_sold'].includes(metric)))
      return reject(
        'Try a country or product breakdown of net revenue, gross sales or units sold for 2010, 2011 or January to November of either year.',
      );
    limit = Number(q.match(/\b(\d{1,3})\b/)?.[1] ?? 5);
    if (limit < 1 || limit > 10 || /monthly|quarterly/.test(q)) return limited();
    if (by === 'product') dimensions.push('product_description');
    const items = [...group[by]].sort((a, b) => (value(b) ?? -Infinity) - (value(a) ?? -Infinity));
    for (const item of items.slice(0, limit)) {
      const labels: Row =
        'country' in item
          ? { country: item.country }
          : { product: item.product, product_description: item.product_description };
      rows.push({ ...labels, [metric]: value(item), matched_records: item.matched_records });
    }
    const leader = rows[0];
    answer = `${leader.product_description ?? leader.country} ranked first by ${name.toLowerCase()} ${range}, with ${formatValue(leader[metric], unit)}. Here are the top ${limit} ${by === 'product' ? 'stock codes' : 'countries'}.`;
    if (by === 'product')
      insights.push({
        insight_type: 'coverage',
        title: 'Product scope',
        description: 'Stock codes also include non-merchandise charges such as postage.',
      });
  } else if (by === 'month' || by === 'year' || by === 'quarter') {
    if (by !== 'month' && (!first.endsWith('-01') || !last.endsWith('-12'))) return limited();
    if (by === 'quarter') dimensions.unshift('year');
    for (const date of timeline.filter((t) => t >= first && t <= last)) {
      const year = date.slice(0, 4),
        month = Number(date.slice(5));
      if ((by === 'year' && month !== 1) || (by === 'quarter' && month % 3 !== 1)) continue;
      const quarter = Math.ceil(month / 3);
      const key = by === 'month' ? date : by === 'quarter' ? year + '-Q' + quarter : year;
      const labels: Row =
        by === 'month' ? { month: date } : by === 'quarter' ? { year, quarter } : { year };
      const item = periods[key];
      rows.push({ ...labels, [metric]: value(item), matched_records: item.matched_records });
    }
    const peak = rows.reduce((a, b) => (Number(a[metric]) >= Number(b[metric]) ? a : b));
    const when =
      by === 'month'
        ? `${monthName(String(peak.month))} ${String(peak.month).slice(0, 4)}`
        : by === 'quarter'
          ? `Q${peak.quarter} ${peak.year}`
          : String(peak.year);
    const maximum = compact(Number(peak[metric]), unit);
    const aggregate = total(metric, first, last);
    const overall = aggregate && value(aggregate);
    answer =
      overall != null
        ? `${name} reached ${compact(overall, unit)} ${range}.`
        : `Here is ${name.toLowerCase()} ${range}.`;
    if (metric === 'net_revenue' && first === '2011-01' && last === '2011-11') {
      const change = ((overall! / periods['2010-01:2010-11'].net_revenue - 1) * 100).toFixed(1);
      answer = `Net revenue reached ${compact(overall!, unit)} ${range}, up ${change}% on the same period in 2010.`;
    }
    if (rows.length > 1 && !predict) {
      answer += ` The peak was ${maximum} in ${when}.`;
      const low = rows.reduce((a, b) => (Number(a[metric]) <= Number(b[metric]) ? a : b));
      const lowest = low.month
        ? `${monthName(String(low.month))} ${String(low.month).slice(0, 4)}`
        : `${low.quarter ? 'Q' + low.quarter + ' ' : ''}${low.year}`;
      insights.push({
        insight_type: 'lowest',
        title: 'Lowest ' + name.toLowerCase(),
        description: `${lowest} recorded ${formatValue(low[metric], unit)}.`,
      });
      if (first === '2011-01' && last === '2011-11' && metric === 'net_revenue') {
        const gap = periods['2011-01:2011-11'].net_revenue - periods['2010-01:2010-11'].net_revenue;
        insights.push({
          insight_type: 'growth',
          title: 'Year-over-year change',
          description: `Net revenue exceeded the same eleven months of 2010 by ${formatValue(gap, unit)}.`,
        });
        recommendations.push({
          category: 'diagnostic',
          priority: 'medium',
          title: 'Investigate the increase in November',
          action:
            'Compare order counts and average order values in October and November to see which contributed more.',
          evidence: `Revenue rose from ${formatValue(periods['2011-10'].net_revenue, unit)} in October to ${formatValue(periods['2011-11'].net_revenue, unit)} in November.`,
        });
      }
    }
  } else {
    const aggregate = total(metric, first, last);
    if (!aggregate) return limited();
    rows.push({ [metric]: value(aggregate), matched_records: aggregate.matched_records });
    answer = `${name} ${range} came to ${formatValue(value(aggregate), unit)}.`;
  }

  const analytics: AdvancedAnalyticsResponse = {
    ...metadata(metric, first, last, dimensions, limit),
    dimensions,
    rows,
    columns: [...dimensions, metric, 'matched_records'],
    row_count: rows.length,
    result_limit: limit ?? (dimensions.length ? 100 : 1),
    has_more_rows: false,
    execution_time_ms: 0,
  };
  const projected = predict ? forecast(metric, rows, horizon) : null;
  if (projected) {
    answer = `The ${projected.selected_model.replaceAll('_', ' ')} model estimates ${formatValue(projected.forecast[0].predicted_value, unit)} in ${name.toLowerCase()} for December 2011.`;
    recommendations.push({
      category: 'forecast_validation',
      priority: 'high',
      title: 'Check the margin of error',
      action: 'Compare the forecast with the errors on the three withheld months.',
      evidence: `Mean absolute error was ${formatValue(projected.test_score.mae, unit)}.`,
    });
  }
  return {
    status: 'success',
    question,
    answer,
    analytics,
    insights,
    recommendations,
    forecast: projected,
    selected_agent: predict
      ? 'forecast'
      : by === 'product'
        ? 'product'
        : metric === 'unique_customers'
          ? 'customer'
          : 'sales',
    routing_reason: `Local Online Retail II sample · ${name} ${range}.`,
    planning_decision: {
      status: 'query',
      plan: {
        metric,
        dimensions,
        start_date: analytics.start_date,
        end_date_exclusive: analytics.end_date_exclusive,
      },
    },
  };
}
