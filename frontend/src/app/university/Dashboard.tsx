'use client';

import Link from 'next/link';
import { useState, type CSSProperties } from 'react';
import {
  ArrowLeft,
  ArrowUp,
  BriefcaseBusiness,
  ChartLine,
  Check,
  ChevronDown,
  Download,
  ExternalLink,
  GraduationCap,
  Landmark,
  Search,
  Table2,
  Users,
  Waypoints,
} from 'lucide-react';
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Logo, Modal, Spark } from '@/components/UI';
import { download } from '@/lib/format';
import { answerCampus, type Campus } from '@/lib/university';
import data from './data.json';
import s from './dashboard.module.css';

const { start, campuses, scores } = data;
const initial = campuses.find((c) => c.id === 170976) ?? campuses[0];
const last = start + initial.history.length - 1;
const end = last + initial.forecast.length;
const trained = last - initial.test.length;
const metrics = [
  { name: 'Students', title: 'Student enrollment', icon: GraduationCap, color: '#315ef1' },
  { name: 'Faculty', title: 'Full-time instructional faculty', icon: Users, color: '#008778' },
  {
    name: 'Staff',
    title: 'Full-time non-instructional staff',
    icon: BriefcaseBusiness,
    color: '#8346ce',
  },
];
const count = (n: number) => n.toLocaleString('en-US');
const axis = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 2 });

function Change({ value, base }: { value: number; base: number }) {
  const percent = (value / base - 1) * 100;
  return (
    <span className={percent < 0 ? s.down : s.up}>
      {percent > 0 ? '+' : ''}
      {percent.toFixed(1)}%
    </span>
  );
}

function exportCsv(campus: Campus) {
  const lines = [...campus.history, ...campus.forecast].map((row, i) => {
    const year = start + i;
    return [
      campus.id,
      year,
      year <= last ? 'Reported' : 'Forecast',
      ...row,
      ...(campus.test[year - trained - 1] ?? ['', '', '']),
    ].join(',');
  });
  const header =
    'IPEDS UNITID,Year,Series,Students,Full-time instructional faculty,Full-time non-instructional staff,Test students,Test faculty,Test staff';
  download(`ipeds-${campus.id}.csv`, [header, ...lines].join('\r\n'), 'text/csv;charset=utf-8');
}

function CampusPicker({ campus, choose }: { campus: Campus; choose: (c: Campus) => void }) {
  const [search, setSearch] = useState('');
  const terms = search.toLowerCase().trim().split(/\s+/);
  const matches = campuses.filter((c) => {
    const key = `${c.name} ${c.state} ${c.id}`.toLowerCase();
    return terms.every((term) => key.includes(term));
  });
  return (
    <>
      <label className="search-box">
        <Search size={18} />
        <input
          type="search"
          aria-label="Search universities"
          placeholder="Name, state code or IPEDS ID"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </label>
      <p className={s.note} role="status">
        {matches.length} of {campuses.length} public four-year institutions
      </p>
      <div className={`picker ${s.list}`}>
        {matches.map((c) => (
          <button key={c.id} onClick={() => choose(c)}>
            <span>{c.name}</span>
            {campus.id === c.id && <Check size={16} color="var(--blue)" />}
            <span className="ml-auto">{c.state}</span>
          </button>
        ))}
      </div>
    </>
  );
}

function Ask({
  campus,
  metric,
  select,
}: {
  campus: Campus;
  metric: number;
  select: (m: number) => void;
}) {
  const [input, setInput] = useState('');
  const [turn, setTurn] = useState<{ question: string; text: string; year?: number }>();
  function ask(question: string) {
    if (!question.trim()) return;
    const answer = answerCampus(campus, start, question, metric, turn?.year);
    if (answer.metric !== undefined) select(answer.metric);
    setTurn({ question, text: answer.text, year: answer.year ?? turn?.year });
    setInput('');
  }
  return (
    <div className={s.ask}>
      <strong>{campus.name}</strong>
      <p>
        Ask about one measure at a time. Answers use this campus’s reported counts through {last} and
        model forecasts through {end}.
      </p>
      <div aria-live="polite">
        {turn && (
          <>
            <p className={s.question}>{turn.question}</p>
            <p>{turn.text}</p>
          </>
        )}
      </div>
      <div className={s.examples}>
        {[
          `How many students in ${last}?`,
          `Forecast faculty in ${end - 1}`,
          `How did staff change from ${last - 5} to ${last}?`,
        ].map((q) => (
          <button key={q} onClick={() => ask(q)}>
            {q}
          </button>
        ))}
      </div>
      <form
        className="search-box"
        onSubmit={(e) => {
          e.preventDefault();
          ask(input);
        }}
      >
        <input
          aria-label="Ask about this university"
          value={input}
          maxLength={300}
          placeholder={turn ? 'Ask a follow-up…' : 'Ask a question…'}
          onChange={(e) => setInput(e.target.value)}
        />
        <button aria-label="Send question" disabled={!input.trim()}>
          <ArrowUp size={18} />
        </button>
      </form>
    </div>
  );
}

function Sparkline({ values }: { values: number[] }) {
  const low = Math.min(...values);
  const range = Math.max(...values) - low || 1;
  const points = values
    .map((v, i) => `${(i / (values.length - 1)) * 100},${36 - (32 * (v - low)) / range}`)
    .join(' ');
  return (
    <svg className={s.spark} viewBox="0 0 100 42" aria-hidden="true">
      <polygon points={`0,42 ${points} 100,42`} fill="currentColor" opacity=".08" />
      <polyline
        points={points}
        fill="none"
        stroke="currentColor"
        strokeLinejoin="round"
        strokeWidth="2.2"
      />
    </svg>
  );
}

function Trend({ campus, metric }: { campus: Campus; metric: number }) {
  const [table, setTable] = useState(false);
  const { color, title, name } = metrics[metric];
  const rows = [...campus.history, ...campus.forecast].map((values, i) => ({
    year: start + i,
    value: values[metric],
    reported: start + i <= last ? values[metric] : null,
    projected: start + i >= last ? values[metric] : null,
  }));
  return (
    <section className={s.box} aria-label="Annual trend">
      <div className={s.row}>
        <h2>{title}</h2>
        <div className={s.toggle}>
          <button aria-label="Chart" aria-pressed={!table} onClick={() => setTable(false)}>
            <ChartLine size={17} />
          </button>
          <button aria-label="Table" aria-pressed={table} onClick={() => setTable(true)}>
            <Table2 size={17} />
          </button>
        </div>
      </div>
      <div className={s.legend}>
        <span>
          Reported {start}–{last}
        </span>
        <span>
          Forecast {last + 1}–{end}
        </span>
      </div>
      <div className={s.plot}>
        {table ? (
          <table>
            <thead>
              <tr>
                <th>Year</th>
                <th>Series</th>
                <th>{name}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.year}>
                  <td>{r.year}</td>
                  <td>{r.year <= last ? 'Reported' : 'Forecast'}</td>
                  <td>{count(r.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={rows} margin={{ top: 12, bottom: 0, left: 0, right: 18 }}>
              <defs>
                <linearGradient id="trend" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={color} stopOpacity=".18" />
                  <stop offset="100%" stopColor={color} stopOpacity=".02" />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 4" stroke="#dce3ef" vertical={false} />
              <XAxis
                dataKey="year"
                tickLine={false}
                tickMargin={10}
                axisLine={false}
                height={34}
                minTickGap={16}
                interval="preserveStartEnd"
                tick={{ fontSize: 12, fill: '#63718a' }}
              />
              <YAxis
                domain={['auto', 'auto']}
                tickFormatter={(v) => axis.format(v)}
                allowDecimals={false}
                tickLine={false}
                axisLine={false}
                width={54}
                tick={{ fontSize: 12, fill: '#63718a' }}
              />
              <ReferenceLine x={last} stroke="#96a6be" strokeDasharray="4 3" />
              <Tooltip
                content={({ active, payload }) => {
                  const point = payload?.[0]?.payload;
                  return active && point ? (
                    <div className={s.tooltip}>
                      {point.year} · {point.year <= last ? 'Reported' : 'Forecast'}
                      <strong>
                        {count(point.value)} {name.toLowerCase()}
                      </strong>
                    </div>
                  ) : null;
                }}
              />
              <Area
                type="linear"
                dataKey="reported"
                stroke={color}
                strokeWidth={3}
                fill="url(#trend)"
                dot={{ strokeWidth: 2, fill: 'white', r: 3 }}
                isAnimationActive={false}
              />
              <Line
                dataKey="projected"
                stroke={color}
                strokeDasharray="6 5"
                strokeWidth={2.5}
                dot={{ strokeWidth: 2, strokeDasharray: 'none', fill: 'white', r: 3 }}
                isAnimationActive={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        )}
      </div>
    </section>
  );
}

function ModelTest({ campus, metric }: { campus: Campus; metric: number }) {
  const model = scores.model[metric],
    baseline = scores.baseline[metric];
  return (
    <section className={`${s.box} ${s.test}`}>
      <div>
        <h2>Forecast accuracy</h2>
        <p>
          Trained through {trained} · Tested on {trained + 1}–{last}
        </p>
        <table>
          <thead>
            <tr>
              <th>{metrics[metric].name}</th>
              <th>Reported</th>
              <th>Predicted</th>
              <th>Difference</th>
            </tr>
          </thead>
          <tbody>
            {campus.test.map((row, i) => {
              const actual = campus.history[trained + 1 - start + i][metric];
              return (
                <tr key={i}>
                  <td>{trained + 1 + i}</td>
                  <td>{count(actual)}</td>
                  <td>{count(row[metric])}</td>
                  <td>
                    {row[metric] > actual ? '+' : ''}
                    {count(row[metric] - actual)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div>
        <h3>Test error across {campuses.length} institutions</h3>
        {[
          ['Ridge regression', model],
          [`Repeat ${trained} count`, baseline],
        ].map(([label, value]) => (
          <div key={label} className={s.score}>
            {label}
            <div>
              <span style={{ width: `${(100 * Number(value)) / Math.max(model, baseline)}%` }} />
            </div>
            <b>{Number(value).toFixed(3)}%</b>
          </div>
        ))}
        <p>
          Lower is better. Error is the sum of absolute differences divided by the total reported count
          for both test years.
        </p>
      </div>
    </section>
  );
}

export default function Dashboard() {
  const [campus, setCampus] = useState<Campus>(initial);
  const [metric, select] = useState(0);
  const [modal, open] = useState<'picker' | 'ask'>();
  const close = () => open(undefined);
  const latest = campus.history.at(-1)!;
  const final = campus.forecast.at(-1)![metric];
  return (
    <div className={s.page} style={{ '--accent': metrics[metric].color } as CSSProperties}>
      <header className={s.header}>
        <div className={s.row}>
          <Link href="/">
            <Logo size={29} />
            Meridian
          </Link>
          <span>University analytics</span>
          <Link href="/">
            <ArrowLeft size={16} />
            Retail workspace
          </Link>
        </div>
      </header>
      <main className={s.content}>
        <div className={`${s.row} ${s.heading}`}>
          <div>
            <h1>
              <button onClick={() => open('picker')} aria-haspopup="dialog" title="Change university">
                {campus.name}
                <ChevronDown size={23} />
              </button>
            </h1>
            <p>
              <Landmark size={15} />
              {campus.state} · Public four-year institution · Fall {last}
            </p>
          </div>
          <div className={s.actions}>
            <button onClick={() => exportCsv(campus)}>
              <Download size={16} />
              Export CSV
            </button>
            <button onClick={() => open('ask')} aria-haspopup="dialog">
              <Spark size={18} />
              Ask Meridian
            </button>
          </div>
        </div>
        <div className={s.cards} role="group" aria-label={`Fall ${last} headcounts`}>
          {metrics.map(({ name, color, icon: Icon }, i) => (
            <button
              key={name}
              className={s.box}
              aria-pressed={metric === i}
              style={{ '--accent': color } as CSSProperties}
              onClick={() => select(i)}
            >
              <span>
                <Icon size={19} />
                {name}
              </span>
              <strong>{count(latest[i])}</strong>
              <small>
                <Change value={latest[i]} base={campus.history.at(-2)![i]} /> vs {last - 1}
              </small>
              <Sparkline values={campus.history.map((r) => r[i])} />
            </button>
          ))}
        </div>
        <div className={s.charts}>
          <Trend campus={campus} metric={metric} />
          <section className={`${s.box} ${s.outlook}`}>
            <h2>
              <Waypoints size={19} />
              {metric === 0 ? 'Enrollment' : metrics[metric].name} forecast
            </h2>
            <div>
              <strong>{count(final)}</strong> in {end}
            </div>
            <p>
              <Change value={final} base={latest[metric]} /> since {last}
            </p>
            <table>
              <thead>
                <tr>
                  <th>Year</th>
                  <th>Forecast</th>
                  <th>Annual change</th>
                </tr>
              </thead>
              <tbody>
                {campus.forecast.map((row, i) => (
                  <tr key={i}>
                    <td>{last + i + 1}</td>
                    <td>{count(row[metric])}</td>
                    <td>
                      <Change value={row[metric]} base={(campus.forecast[i - 1] ?? latest)[metric]} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
        <ModelTest campus={campus} metric={metric} />
        <details className={s.about}>
          <summary>Data source and forecasting method</summary>
          <p>
            <a
              href="https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx?fromIpeds=true&gotoReportId=7"
              target="_blank"
              rel="noreferrer"
            >
              NCES IPEDS <ExternalLink size={13} />
            </a>{' '}
            · Institution {campus.id} · {start}–{last}. Includes {campuses.length} of {data.eligible}{' '}
            institutions classified as public four-year in {last} with positive headcounts every year.
            This subset does not represent all universities.
          </p>
          <p>
            Students include everyone enrolled in fall. Faculty counts full-time instructional employees
            with faculty status. Staff counts full-time employees outside instruction. Part-time
            employees and instructors without faculty status are excluded.
          </p>
          <p>
            Ridge regression learns annual growth from four years of counts across institutions. For
            testing, both predictions use data through {trained} only. The model is then retrained
            through {last} and each projection feeds the next. These estimates are experimental. Years
            after {last} are forecasts even when those years have passed.
          </p>
        </details>
      </main>
      {modal === 'picker' && (
        <Modal title="Change university" onClose={close}>
          <CampusPicker
            campus={campus}
            choose={(c) => {
              setCampus(c);
              close();
            }}
          />
        </Modal>
      )}
      {modal === 'ask' && (
        <Modal title="Ask Meridian" onClose={close}>
          <Ask campus={campus} metric={metric} select={select} />
        </Modal>
      )}
    </div>
  );
}
