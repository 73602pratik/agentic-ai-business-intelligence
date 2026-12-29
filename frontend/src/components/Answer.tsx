import { memo, useState } from 'react';
import { ChevronDown, Lightbulb, Route, ThumbsDown, ThumbsUp } from 'lucide-react';
import { describeError } from '@/lib/api';
import type { Message, Rating } from '@/lib/types';
import { humanize, monthlySummary, segmentSummary } from '@/lib/format';
import { CopyButton, Highlight, Spark, Modal } from './UI';
import { Result, Warning } from './Result';

export function AssistantMark() {
  return (
    <span className="assistant-mark">
      <Spark size={21} />
    </span>
  );
}

type AnswerProps = {
  message: Message;
  live: boolean;
  onRate: (id: string, rating: Rating) => Promise<void>;
};

const feedback = [
  { rating: 'up', label: 'Helpful', Icon: ThumbsUp },
  { rating: 'down', label: 'Not helpful', Icon: ThumbsDown },
] as const;

export const Answer = memo(function Answer({ message, live, onRate }: AnswerProps) {
  const [details, setDetails] = useState(false);
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [ratingError, setRatingError] = useState('');
  async function rate(rating: Rating) {
    setSaving(true);
    setRatingError('');
    try {
      await onRate(message.id, rating);
    } catch (e) {
      setRatingError('Feedback could not be saved. ' + describeError(e));
    } finally {
      setSaving(false);
    }
  }
  const result = message.response_payload;
  const data = result?.analytics ?? message.analytics_result;
  const agent = result?.selected_agent;
  const summary =
    live && result ? ((data && segmentSummary(data)) ?? monthlySummary(result)) : undefined;
  const hasInsights = !!(result?.insights?.length || result?.recommendations?.length);
  const hasRows = !!(data?.rows?.length && data.columns && data.dimensions && data.status === 'success');
  return (
    <article className="assistant">
      <AssistantMark />
      <div className="assistant-body">
        <div className="assistant-header">
          <span>Meridian</span>
          {result && (
            <button className="agent" onClick={() => setDetails(true)} title="See analysis details">
              {agent && agent !== 'unsupported' ? humanize(agent) + ' agent' : 'Assistant details'}{' '}
              <ChevronDown size={13} />
            </button>
          )}
        </div>
        {result?.status && result.status !== 'success' && (
          <div className="status-label">
            {
              {
                no_data: 'No matching data',
                clarification: 'More detail needed',
                unsupported: 'Outside the available data',
              }[result.status]
            }
          </div>
        )}
        <div className="prose-answer">
          <Highlight text={summary ?? message.content} />
        </div>
        {summary && (
          <details className="mt-2 text-[13px] text-slate-600">
            <summary>Full agent response</summary>
            <p className="mt-2 whitespace-pre-wrap">{message.content}</p>
          </details>
        )}
        {hasRows && data && <Result data={data} forecast={result?.forecast} />}
        {!hasRows && data?.coverage_warning && <Warning text={data.coverage_warning} />}
        <div className="answer-actions">
          {hasInsights && (
            <button aria-expanded={open} className="text-action" onClick={() => setOpen(!open)}>
              <Lightbulb size={16} />
              Key insights
              <ChevronDown size={14} className={open ? 'rotate-180' : ''} />
            </button>
          )}
          {hasInsights && <span className="divider" />}
          <CopyButton text={message.content} />
          {result && (
            <button
              aria-label="Agent details"
              title="Agent details"
              className="icon-btn"
              onClick={() => setDetails(true)}
            >
              <Route size={16} />
            </button>
          )}
          {(!live || !message.localOnly) && (
            <div role="group" aria-label="Rate this answer" aria-busy={saving} className="feedback">
              {feedback.map(({ rating, label, Icon }) => {
                const selected = message.rating === rating;
                return (
                  <button
                    key={rating}
                    className="icon-btn"
                    aria-label={label}
                    title={selected ? 'Clear rating' : label}
                    aria-pressed={selected}
                    disabled={saving}
                    onClick={() => void rate(selected ? null : rating)}
                  >
                    <Icon size={16} fill={selected ? 'currentColor' : 'none'} />
                  </button>
                );
              })}
            </div>
          )}
        </div>
        {ratingError && (
          <p className="error-text mt-1 text-sm" role="alert">
            {ratingError}
          </p>
        )}
        {open && (
          <section className="insights">
            {result?.insights?.map((item, i) => (
              <div key={i}>
                <h4>{item.title}</h4>
                <p>{item.description}</p>
              </div>
            ))}
            {!!result?.recommendations?.length && <h3 className="font-semibold">Recommendations</h3>}
            {result?.recommendations?.map((item, i) => (
              <div key={i}>
                <h4>
                  {item.title} <small>{item.priority} priority</small>
                </h4>
                <p>{item.action}</p>
                <p className="mt-1 italic">{item.evidence}</p>
              </div>
            ))}
          </section>
        )}
      </div>
      {details && result && (
        <Modal title="Analysis details" onClose={() => setDetails(false)}>
          <dl className="info-list">
            <dt>Source</dt>
            <dd>{live ? 'Online Retail II · FastAPI' : 'Online Retail II · Local demo aggregates'}</dd>
            <dt>Agent</dt>
            <dd>{humanize(result.selected_agent)}</dd>
            <dt>Routing</dt>
            <dd>{result.routing_reason}</dd>
            {result.resolved_question && (
              <>
                <dt>Interpreted question</dt>
                <dd>{result.resolved_question}</dd>
              </>
            )}
            {data && (
              <>
                <dt>Metric</dt>
                <dd>
                  {data.metric_name} · {data.description}
                </dd>
                <dt>Query period</dt>
                <dd>
                  {data.start_date} up to, but excluding, {data.end_date_exclusive}
                </dd>
                <dt>Data coverage</dt>
                <dd>
                  {data.source_start_date} – {data.source_end_date}
                </dd>
                <dt>Rows returned</dt>
                <dd>{data.row_count}</dd>
                {live && (
                  <>
                    <dt>SQL duration</dt>
                    <dd>{data.execution_time_ms.toLocaleString('en-GB')} ms</dd>
                    <dt>Cache</dt>
                    <dd>{result.cache_hit ? 'Hit' : 'Miss'}</dd>
                  </>
                )}
              </>
            )}
          </dl>
          {result.planning_decision?.plan && (
            <details className="mt-4 text-sm">
              <summary>Query plan</summary>
              <pre className="sql mt-2">{JSON.stringify(result.planning_decision.plan, null, 2)}</pre>
            </details>
          )}
        </Modal>
      )}
    </article>
  );
});
