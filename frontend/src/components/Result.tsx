import { useState } from 'react';
import {
  ChartColumn,
  ChartLine,
  ChevronDown,
  CodeXml,
  Download,
  Maximize2,
  Table2,
  TriangleAlert,
} from 'lucide-react';
import { downloadCsv, formatValue, humanize, shortMonth, tableData } from '@/lib/format';
import type {
  AdvancedAnalyticsResponse as Data,
  ForecastResult as Forecast,
  Cell,
  Row,
} from '@/lib/types';
import { Chart, type ChartType } from './Chart';
import { Modal, CopyButton } from './UI';

type Props = { data: Data; forecast?: Forecast | null };
function Table({ data, forecast }: Props) {
  const { columns, rows }: { columns: string[]; rows: Row[] } = tableData(data, forecast);
  const [order, setOrder] = useState({ col: '', direction: 1 });
  const sorted = order.col
    ? [...rows].sort((a, b) => {
        const [x, y] = [a[order.col], b[order.col]];
        const numeric = (v: Cell) => v !== null && Number.isFinite(Number(v));
        return (
          order.direction *
          (numeric(x) && numeric(y)
            ? Number(x) - Number(y)
            : String(x ?? '').localeCompare(String(y ?? ''), 'en', { numeric: true }))
        );
      })
    : rows;
  return (
    <div className="scroll-table" tabIndex={0}>
      <table>
        <thead>
          <tr>
            {columns.map((col) => (
              <th
                key={col}
                aria-sort={
                  order.col === col ? (order.direction === 1 ? 'ascending' : 'descending') : 'none'
                }
              >
                <button
                  onClick={() => setOrder({ col, direction: order.col === col ? -order.direction : 1 })}
                >
                  {humanize(col)}
                  {order.col === col ? (order.direction === 1 ? ' ↑' : ' ↓') : ''}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row, i) => (
            <tr key={i}>
              {columns.map((col) => (
                <td key={col}>
                  {[data.metric_id, 'actual_value', 'predicted_value'].includes(col)
                    ? formatValue(row[col], data.unit)
                    : col === 'month'
                      ? shortMonth(String(row[col]), true)
                      : col === 'matched_records'
                        ? formatValue(row[col], '')
                        : (row[col] ?? '—')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ForecastDetails({ forecast: f }: { forecast: Forecast }) {
  return (
    <div className="forecast-info">
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        {f.forecast.map((point) => (
          <div key={point.period}>
            <span className="fine">{shortMonth(point.period, true)}</span>
            <b className="block">{formatValue(point.predicted_value, f.unit)}</b>
          </div>
        ))}
      </div>
      <details className="mt-3">
        <summary>Model evaluation · {humanize(f.selected_model)}</summary>
        <p className="my-2">
          Training covered {f.training_months} months, validation {f.validation_months} months and
          testing {f.test_months} months. The test mean absolute error was{' '}
          {formatValue(f.test_score.mae, f.unit)} and the root mean squared error was{' '}
          {formatValue(f.test_score.rmse, f.unit)}.
        </p>
        <div className="scroll-table">
          <table>
            <thead>
              <tr>
                <th>Validation model</th>
                <th>MAE</th>
                <th>RMSE</th>
              </tr>
            </thead>
            <tbody>
              {f.validation_scores.map((v) => (
                <tr key={v.model}>
                  <td>{humanize(v.model)}</td>
                  <td>{formatValue(v.mae, f.unit)}</td>
                  <td>{formatValue(v.rmse, f.unit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      {f.warnings.map((w, i) => (
        <p key={i} className="fine mt-2">
          {w}
        </p>
      ))}
    </div>
  );
}

export function Result({ data, forecast }: Props) {
  const [expanded, expand] = useState(false);
  const canPlot = data.dimensions.length > 0 && data.rows.length > 1;
  const scalar = !data.dimensions.length && data.rows.length === 1;
  const [tab, setTab] = useState(canPlot ? 'Chart' : scalar ? 'Value' : 'Table');
  const temporal = ['month', 'date', 'year', 'quarter'].includes(data.dimensions[0]);
  const [type, setType] = useState<ChartType>(temporal ? 'line' : 'bar');
  const tabs = [
    { name: scalar ? 'Value' : 'Chart', icon: ChartLine, show: scalar || canPlot },
    { name: 'Table', icon: Table2, show: true },
    { name: 'SQL', icon: CodeXml, show: !!data.sql },
  ];
  const metric = humanize(data.metric_name.toLowerCase());
  const title = forecast
    ? metric + ' forecast'
    : data.dimensions[0] === 'month'
      ? 'Monthly ' + metric.toLowerCase()
      : data.dimensions.length
        ? metric + ' by ' + data.dimensions.join(' and ').replaceAll('_', ' ')
        : metric;
  const content = (large = false) => (
    <div className="result-card">
      <div className="result-tools">
        <div className="flex h-full items-stretch gap-5" role="group" aria-label="Result view">
          {tabs
            .filter((t) => t.show)
            .map(({ name, icon: Icon }) => (
              <button
                key={name}
                aria-pressed={tab === name}
                className="result-tab"
                onClick={() => setTab(name)}
              >
                <Icon size={16} />
                {name}
              </button>
            ))}
        </div>
        <div className="flex items-center gap-1">
          <button
            className="icon-btn"
            title="Download CSV"
            aria-label="Download CSV"
            onClick={() => downloadCsv(data, forecast)}
          >
            <Download size={17} />
          </button>
          {!large && (
            <button
              className="icon-btn"
              title="Expand result"
              aria-label="Expand result"
              onClick={() => expand(true)}
            >
              <Maximize2 size={16} />
            </button>
          )}
        </div>
      </div>
      {tab === 'Chart' && (
        <div className="chart-body">
          <div className="chart-title">
            <div>
              <span className="font-semibold">{title}</span>{' '}
              <span className="chart-unit">({data.unit})</span>
            </div>
            {!forecast && (
              <label className="chart-select">
                {type === 'line' ? <ChartLine size={15} /> : <ChartColumn size={15} />}
                {type === 'line' ? 'Line' : 'Bar'}
                <ChevronDown size={14} />
                <select
                  aria-label="Chart type"
                  value={type}
                  onChange={(e) => setType(e.target.value as ChartType)}
                >
                  <option value="line">Line</option>
                  <option value="bar">Bar</option>
                </select>
              </label>
            )}
            {forecast && <div className="text-xs font-medium text-[#8450d0]">┄ Forecast</div>}
          </div>
          <Chart data={data} forecast={forecast} type={type} large={large} />
        </div>
      )}
      {tab === 'Table' && <Table data={data} forecast={forecast} />}
      {tab === 'Value' && (
        <div className="p-6">
          <div className="fine">{metric}</div>
          <p className="my-2 text-3xl font-semibold">
            {formatValue(data.rows[0][data.metric_id], data.unit)}
          </p>
          <p className="fine">{data.description}</p>
        </div>
      )}
      {tab === 'SQL' && (
        <div className="relative">
          <div className="absolute right-2 top-2 rounded-md bg-white">
            <CopyButton text={data.sql} label="Copy SQL" />
          </div>
          <pre className="sql">{data.sql}</pre>
        </div>
      )}
      {forecast && <ForecastDetails forecast={forecast} />}
    </div>
  );
  return (
    <div className="result-wrap">
      {content()}
      {expanded && (
        <Modal title="Analysis details" onClose={() => expand(false)} wide>
          {content(true)}
        </Modal>
      )}
      {data.coverage_warning && <Warning text={data.coverage_warning} />}
      {data.has_more_rows && (
        <Warning
          text={`Limited to ${data.row_count} rows. Narrow your question to see the remaining groups.`}
        />
      )}
    </div>
  );
}

export function Warning({ text }: { text: string }) {
  return (
    <div className="warning">
      <TriangleAlert size={16} className="shrink-0" />
      <p>{text}</p>
    </div>
  );
}
