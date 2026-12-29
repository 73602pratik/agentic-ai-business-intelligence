import { memo, useId } from 'react';
import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { asNumber, compact, formatValue, shortMonth } from '@/lib/format';
import type { AdvancedAnalyticsResponse, ForecastResult } from '@/lib/types';

export type ChartType = 'line' | 'bar';

export const Chart = memo(function Chart({
  data,
  forecast,
  type,
  large,
}: {
  data: AdvancedAnalyticsResponse;
  forecast?: ForecastResult | null;
  type: ChartType;
  large: boolean;
}) {
  const id = useId().replaceAll(':', '');
  const monthly = data.dimensions.length === 1 && data.dimensions[0] === 'month';
  const timeSeries =
    data.dimensions.length === 1 && ['month', 'date', 'year'].includes(data.dimensions[0]);
  const rows = data.rows.map((row) => ({
    label: data.dimensions.map((d) => String(row[d] ?? 'Unknown')).join(' · '),
    value: asNumber(row[data.metric_id]),
    projected: null as number | null,
  }));
  if (timeSeries) rows.sort((a, b) => a.label.localeCompare(b.label));
  const points = rows.slice(0, timeSeries ? 100 : 12);
  if (forecast && points.length) {
    const last = points[points.length - 1];
    last.projected = last.value;
    for (const p of forecast.forecast) {
      points.push({ label: p.period.slice(0, 7), value: null, projected: asNumber(p.predicted_value) });
    }
  }
  const multiYear = monthly && points[0]?.label.slice(0, 4) !== points.at(-1)?.label.slice(0, 4);
  const unit = data.unit;
  const label = (s: string) =>
    monthly ? shortMonth(s, multiYear) : s.length > 15 ? s.slice(0, 13) + '…' : s;
  const primary = '#3561f4';
  const dot = { stroke: primary, strokeWidth: 2.2, r: 3.75, fill: '#fff' };
  return (
    <>
      <div className={large ? 'plot large-plot' : 'plot'} aria-label={data.metric_name}>
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <ComposedChart data={points} margin={{ left: 0, top: 10, right: 19, bottom: 0 }}>
            <defs>
              <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor="#527bff" stopOpacity=".29" />
                <stop offset="100%" stopColor="#527bff" stopOpacity=".025" />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="#dee4ef" vertical={false} strokeDasharray="4 4" />
            <XAxis
              dataKey="label"
              axisLine={{ stroke: '#e0e5ee' }}
              tickLine={false}
              tickMargin={10}
              tickFormatter={label}
              minTickGap={14}
              tick={{ fontSize: 12, fill: '#687790' }}
              height={31}
            />
            <YAxis
              axisLine={false}
              tickLine={false}
              tickMargin={10}
              tickCount={5}
              domain={[(min: number) => Math.min(min, 0), 'auto']}
              width={58}
              tickFormatter={(v) => compact(v, unit)}
              tick={{ fontSize: 12, fill: '#687790' }}
            />
            <Tooltip
              cursor={{ stroke: '#94affb', strokeDasharray: '4 3', fill: '#3968f00b' }}
              content={({ active, payload, label: point }) => {
                const item = payload?.[0]?.payload as (typeof points)[number] | undefined;
                if (!active || !item) return null;
                const projected = item.value == null && item.projected != null;
                return (
                  <div className="plot-tooltip">
                    <div>
                      {monthly ? shortMonth(String(point), true) : point}
                      {projected ? ' · Forecast' : ''}
                    </div>
                    <b>{formatValue(projected ? item.projected : item.value, unit)}</b>
                  </div>
                );
              }}
            />
            {type === 'line' ? (
              <Area
                dataKey="value"
                type="monotone"
                stroke={primary}
                strokeWidth={2.8}
                fill={`url(#${id})`}
                dot={points.length > 35 ? false : dot}
                activeDot={{ r: 5.5, fill: primary, stroke: '#fff', strokeWidth: 2 }}
                isAnimationActive={false}
              />
            ) : (
              <Bar
                dataKey="value"
                fill={primary}
                maxBarSize={52}
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              />
            )}
            {forecast && (
              <Line
                dataKey="projected"
                type="monotone"
                stroke="#8751d9"
                strokeDasharray="5 4"
                strokeWidth={2.6}
                dot={{ ...dot, stroke: '#8751d9' }}
                isAnimationActive={false}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      {rows.length > points.length && (
        <p className="fine">
          Showing the first {points.length} of {rows.length} rows. Open the table for all returned rows.
        </p>
      )}
    </>
  );
});
