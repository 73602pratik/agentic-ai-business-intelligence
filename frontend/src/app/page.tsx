'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowUpRight,
  ChartLine,
  ChevronRight,
  Database,
  Package,
  TrendingUp,
  Users,
} from 'lucide-react';
import { Account, Help, Source } from '@/components/Panels';
import { ChatPicker, ExportDialog, Navigation, TopBar, type Panel } from '@/components/Navigation';
import { Answer, AssistantMark } from '@/components/Answer';
import { Composer } from '@/components/Composer';
import { Metrics } from '@/components/Metrics';
import { Modal, Spark } from '@/components/UI';
import { describeError, request } from '@/lib/api';
import { welcomeExamples, readLocal, writeLocal, suggestions } from '@/lib/conversations';
import type { Session } from '@/lib/types';
import { useChats } from '@/lib/useChats';

const progress: Record<string, string> = {
  connecting: 'Connecting to Meridian…',
  checking: 'Checking for a saved answer…',
  context: 'Reading conversation…',
  routing: 'Choosing an agent…',
  planning: 'Planning analysis…',
  validating: 'Validating the query…',
  querying: 'Querying the warehouse…',
  forecasting: 'Building the forecast…',
  composing: 'Preparing the answer…',
  saving: 'Saving the answer…',
};

export default function Page() {
  const [session, setSession] = useState<Session | null>(null);
  const [problem, error] = useState('');
  const channel = useRef<BroadcastChannel | null>(null);
  useEffect(() => {
    const c = new AbortController();
    const refresh = () =>
      request<Session>('/api/session', { signal: c.signal })
        .then((result) => {
          if (!c.signal.aborted) {
            setSession(result);
            error('');
          }
        })
        .catch((e) => {
          if (!c.signal.aborted) error(describeError(e));
        });
    void refresh();
    if (typeof BroadcastChannel !== 'undefined') {
      channel.current = new BroadcastChannel('meridian:session');
      channel.current.onmessage = refresh;
    }
    const expired = () => {
      setSession({ configured: true, user: null });
      error('Session expired. Sign in again to resume your live chats.');
    };
    window.addEventListener('session-expired', expired);
    return () => {
      c.abort();
      channel.current?.close();
      window.removeEventListener('session-expired', expired);
    };
  }, []);
  if (!session)
    return (
      <div className="boot">
        {problem ? (
          <>
            <p>{problem}</p>
            <button className="primary" onClick={() => location.reload()}>
              Retry
            </button>
          </>
        ) : (
          <span className="spinner" role="status" aria-label="Opening workspace" />
        )}
      </div>
    );
  return (
    <Workspace
      key={session.user || 'demo'}
      session={session}
      change={(next) => {
        channel.current?.postMessage('refresh');
        error('');
        setSession(next);
      }}
      notice={problem}
      dismiss={() => error('')}
    />
  );
}

function Workspace({
  session,
  change,
  notice,
  dismiss,
}: {
  session: Session;
  change: (s: Session) => void;
  notice: string;
  dismiss: () => void;
}) {
  const live = !!session.user;
  const [panel, open] = useState<Panel | null>(null);
  const [collapsed, collapse] = useState(false);
  const [mobile, drawer] = useState(false);
  const [toast, setToast] = useState('');
  const savedKey = 'saved:' + (session.user || 'demo');
  const [saved, setSaved] = useState<string[]>(() => readLocal(savedKey, []));
  const [prompts, showPrompts] = useState(() => readLocal('prompts', true));
  const chat = useChats(live, setToast);
  const { current, messages, loading, pending, busy } = chat;
  const last = messages.at(-1);
  const viewport = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const [composer, resetComposer] = useState({ id: 0, question: '' });

  function close() {
    open(null);
  }
  function onSave(id: string) {
    const has = saved.includes(id);
    const next = has ? saved.filter((item) => item !== id) : [id, ...saved];
    setSaved(next);
    setToast(
      writeLocal(savedKey, next)
        ? has
          ? 'Removed from saved chats'
          : 'Chat saved'
        : 'Saved for this session only',
    );
  }
  const select = chat.select;
  const navigate = useCallback(
    (id: string) => {
      drawer(false);
      open(null);
      resetComposer((prev) => ({ id: prev.id + 1, question: '' }));
      void select(id);
      if (!id) requestAnimationFrame(() => input.current?.focus());
    },
    [select],
  );
  function edit(question: string) {
    if (input.current?.value.trim()) {
      setToast('Finish your draft before editing this question.');
    } else {
      resetComposer((prev) => ({ id: prev.id + 1, question }));
    }
    requestAnimationFrame(() => input.current?.focus());
  }
  function ask(question: string) {
    close();
    drawer(false);
    void chat.ask(question);
  }
  useEffect(() => {
    function keydown(e: KeyboardEvent) {
      if (e.key === 'Escape' && !panel) drawer(false);
      if (!e.ctrlKey && !e.metaKey) return;
      if (e.key.toLowerCase() === 'k') {
        e.preventDefault();
        open('search');
      }
      if (e.shiftKey && e.key.toLowerCase() === 'o') {
        e.preventDefault();
        navigate('');
      }
    }
    window.addEventListener('keydown', keydown);
    return () => window.removeEventListener('keydown', keydown);
  }, [navigate, panel]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(''), 2350);
    return () => clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    const view = viewport.current;
    if (!view) return;
    const turn = Array.from(view.querySelectorAll<HTMLElement>('.question')).at(-1);
    view.scrollTop =
      pending || chat.error ? view.scrollHeight : messages.length > 2 && turn ? turn.offsetTop - 14 : 0;
  }, [last?.id, messages.length, pending, loading, chat.error]);

  const shared = { current, open, saved, onSave };
  const sidebar = (
    <Navigation
      {...shared}
      threads={chat.threads}
      user={session.user}
      busy={busy}
      onNew={() => navigate('')}
      onSelect={navigate}
      onClose={() => drawer(false)}
      historyError={chat.historyError}
      reload={() => void chat.load()}
    />
  );
  const disabled = !!loading || busy || chat.reloadNeeded;
  const ready = !disabled && !pending;
  const visible = !!(messages.length || pending || chat.error);
  return (
    <div className={`workspace ${collapsed ? 'collapsed' : ''} ${mobile ? 'drawer-open' : ''}`}>
      {mobile && <button className="scrim" onClick={() => drawer(false)} aria-label="Dismiss sidebar" />}
      {sidebar}
      <main>
        <TopBar
          {...shared}
          live={live}
          canExport={messages.length > 0}
          toggle={() =>
            matchMedia('(max-width: 800px)').matches ? drawer(!mobile) : collapse(!collapsed)
          }
        />
        {notice && (
          <button className="session-notice" onClick={dismiss}>
            {notice} · Dismiss
          </button>
        )}
        <div className="timeline" ref={viewport} aria-busy={!!loading || busy}>
          {loading || busy ? (
            <div className="boot" role="status">
              <span className="spinner" aria-hidden />
              <span className="fine">{loading || 'Loading chat…'}</span>
            </div>
          ) : !visible ? (
            <Welcome ask={ask} start={() => open('metrics')} />
          ) : (
            <div className="thread">
              {messages.length === 100 && <p className="fine mb-3">Showing the last 100 messages.</p>}
              {messages.map((m) =>
                m.role === 'user' ? (
                  <UserQuestion key={m.id} text={m.content} />
                ) : (
                  <Answer message={m} live={live} onRate={chat.rate} key={m.id} />
                ),
              )}
              {pending && (
                <>
                  <UserQuestion text={pending} />
                  <div className="assistant items-center" role="status" aria-atomic="true">
                    <AssistantMark />
                    <span className="thinking">
                      {live && Object.hasOwn(progress, chat.stage)
                        ? progress[chat.stage]
                        : 'Analysing your question…'}
                    </span>
                  </div>
                </>
              )}
              {chat.failed && <UserQuestion text={chat.failed} />}
              {chat.error && (
                <div className="error-box" role="alert">
                  {chat.error}
                  {chat.reloadNeeded && current ? (
                    <button className="text-link" onClick={() => void select(current.id)}>
                      Reopen chat
                    </button>
                  ) : (
                    chat.failed && (
                      <div className="flex flex-wrap gap-x-4">
                        <button className="text-link" onClick={() => ask(chat.failed!)}>
                          Try again
                        </button>
                        <button className="text-link" onClick={() => edit(chat.failed!)}>
                          Edit question
                        </button>
                      </div>
                    )
                  )}
                </div>
              )}
              {ready && !chat.error && prompts && last?.response_payload && (
                <div className="suggestions">
                  {suggestions(last.response_payload).map(({ question, label }) => (
                    <button key={question} title={question} onClick={() => ask(question)}>
                      {label}
                      <ArrowUpRight size={14} />
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
        <Composer
          key={composer.id}
          ref={input}
          initialQuestion={composer.question}
          followup={visible}
          pending={!!pending}
          disabled={disabled}
          onSend={ask}
          onStop={chat.stop}
          onData={() => open('source')}
        />
      </main>
      {toast && (
        <div className="toast" role="status">
          {toast}
        </div>
      )}
      {(panel === 'search' || panel === 'saved') && (
        <ChatPicker
          threads={panel === 'saved' ? chat.threads.filter((t) => saved.includes(t.id)) : chat.threads}
          close={close}
          onSelect={navigate}
          mode={panel}
        />
      )}
      {panel === 'export' && current && (
        <ExportDialog title={current.title} messages={messages} live={live} close={close} />
      )}
      {panel === 'metrics' && (
        <Modal title="Metric explorer" onClose={close}>
          {ready ? (
            <Metrics live={live} onAsk={ask} />
          ) : (
            <p>Finish the current request or start a new chat to explore metrics.</p>
          )}
        </Modal>
      )}
      {panel === 'account' && <Account session={session} close={close} change={change} />}
      {panel === 'source' && <Source live={live} close={close} />}
      {panel === 'help' && <Help close={close} />}
      {panel === 'settings' && (
        <Modal title="Settings" onClose={close}>
          <div className="stack">
            <label className="flex items-center gap-3">
              <input
                type="checkbox"
                checked={prompts}
                onChange={(e) => {
                  showPrompts(e.target.checked);
                  writeLocal('prompts', e.target.checked);
                }}
              />
              Show suggested follow-up questions
            </label>
            <button className="setting-row" onClick={() => open('source')}>
              Dataset · Online Retail II
              <ChevronRight size={16} />
            </button>
            <button className="setting-row" onClick={() => open('account')}>
              {live ? 'Manage live session' : 'Connect to live data'}
              <ChevronRight size={16} />
            </button>
            <p className="fine">
              Saved chat bookmarks and preferences are stored in this browser.{' '}
              {live
                ? 'Live conversations are stored by your workspace.'
                : 'Demo conversations are stored on this device.'}
            </p>
          </div>
        </Modal>
      )}
    </div>
  );
}

function UserQuestion({ text }: { text: string }) {
  return (
    <section className="question" aria-label="Your question">
      <p>{text}</p>
    </section>
  );
}

function Welcome({ ask, start }: { ask: (q: string) => void; start: () => void }) {
  return (
    <div className="welcome">
      <div className="welcome-icon">
        <Spark size={38} />
      </div>
      <h2>What would you like to explore?</h2>
      <p>Ask about sales, customers and products in Online Retail II.</p>
      <div className="examples">
        {[ChartLine, Package, Users, TrendingUp].map((Icon, i) => {
          const [title, q] = welcomeExamples[i];
          return (
            <button key={title} onClick={() => ask(q)}>
              <Icon size={20} />
              <b>{title}</b>
              <span>{q}</span>
            </button>
          );
        })}
      </div>
      <button className="text-action" onClick={start}>
        <Database size={16} />
        Explore all metrics
        <ArrowUpRight size={15} />
      </button>
    </div>
  );
}
