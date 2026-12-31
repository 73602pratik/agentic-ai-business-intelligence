import { useState } from 'react';
import Link from 'next/link';
import {
  Bookmark,
  ChartNoAxesCombined,
  Check,
  ChevronsUpDown,
  CircleHelp,
  Download,
  FileText,
  GraduationCap,
  MessageSquare,
  PanelLeft,
  Plus,
  Search,
  Settings2,
  Table2,
  X,
  ChevronDown,
} from 'lucide-react';
import { download, downloadCsv, transcript } from '@/lib/format';
import type { Conversation, Message, Session } from '@/lib/types';
import { Logo, Modal } from './UI';

export type Panel =
  'search' | 'saved' | 'account' | 'metrics' | 'help' | 'source' | 'export' | 'settings';
type Shared = {
  current?: Conversation;
  saved: string[];
  onSave: (id: string) => void;
  open: (panel: Panel) => void;
};
interface NavProps extends Shared {
  user: Session['user'];
  threads: Conversation[];
  onSelect: (id: string) => void;
  onNew: () => void;
  onClose: () => void;
  busy: boolean;
  historyError: string;
  reload: () => void;
}

export function Navigation({
  user,
  threads,
  current,
  saved,
  onSave,
  open,
  onSelect,
  onNew,
  onClose,
  busy,
  historyError,
  reload,
}: NavProps) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <Logo size={31} />
        Meridian
        <button className="icon-btn close-side" onClick={onClose} aria-label="Close navigation">
          <X size={19} />
        </button>
      </div>
      <nav className="navigation" aria-label="Workspace">
        <button className="new-chat" onClick={onNew}>
          <Plus size={19} />
          New chat
        </button>
        <button onClick={() => open('search')}>
          <Search />
          Search chats<kbd className="ml-auto">Ctrl K</kbd>
        </button>
        <button onClick={() => open('saved')}>
          <Bookmark />
          Saved chats
        </button>
        <button onClick={() => open('metrics')}>
          <ChartNoAxesCombined />
          Metric explorer
        </button>
        <Link href="/university" prefetch={false}>
          <GraduationCap />
          University analytics
        </Link>
      </nav>
      <div className="history">
        <h2>Recent chats</h2>
        <div className="history-scroll">
          {busy && <p className="aside-note">Loading chats…</p>}
          {historyError && (
            <p className="aside-note" role="alert">
              {historyError}{' '}
              <button className="text-link" onClick={reload}>
                Retry
              </button>
            </p>
          )}
          {!busy && !historyError && !threads.length && (
            <p className="aside-note">Your conversations will appear here.</p>
          )}
          {threads.map((thread) => (
            <div
              className={`history-row ${current?.id === thread.id ? 'selected' : ''}`}
              key={thread.id}
            >
              <button
                aria-current={current?.id === thread.id ? 'page' : undefined}
                onClick={() => onSelect(thread.id)}
                title={thread.title}
              >
                <MessageSquare size={15} />
                <span className="truncate">{thread.title}</span>
              </button>
              <button
                className={saved.includes(thread.id) ? 'quick-save marked' : 'quick-save'}
                aria-label={`${saved.includes(thread.id) ? 'Unsave' : 'Save'} ${thread.title}`}
                onClick={() => onSave(thread.id)}
              >
                <Bookmark size={14} fill={saved.includes(thread.id) ? 'currentColor' : 'none'} />
              </button>
            </div>
          ))}
          {user && threads.length === 100 && <p className="aside-note">Showing the latest 100 chats.</p>}
        </div>
      </div>
      <div className="sidebar-footer">
        <button onClick={() => open('help')}>
          <CircleHelp />
          Help & shortcuts
        </button>
        <button onClick={() => open('settings')}>
          <Settings2 />
          Settings
        </button>
        <button className="profile" onClick={() => open('account')}>
          <span className="avatar">{user ? (user === 'user_a' ? 'UA' : 'UB') : 'DU'}</span>
          <span>
            <b>{user ? (user === 'user_a' ? 'User A' : 'User B') : 'Demo user'}</b>
            <small>{user ? 'Live workspace' : 'Demo workspace'}</small>
          </span>
          <ChevronsUpDown size={16} className="ml-auto text-slate-500" />
        </button>
      </div>
    </aside>
  );
}

export function TopBar({
  current,
  saved,
  onSave,
  open,
  toggle,
  live,
  canExport,
}: Shared & { toggle: () => void; live: boolean; canExport: boolean }) {
  const marked = !!current && saved.includes(current.id);
  return (
    <header className="topbar">
      <button className="icon-btn" onClick={toggle} aria-label="Toggle sidebar" title="Toggle sidebar">
        <PanelLeft size={19} />
      </button>
      <span className="divider" />
      <h1 className="truncate">{current?.title || 'New chat'}</h1>
      <div className="ml-auto flex shrink-0 items-center gap-2">
        <button
          className="mode"
          aria-label={live ? 'Live account' : 'Sign in to live workspace'}
          onClick={() => open('account')}
        >
          <i className={live ? 'live' : ''} />
          {live ? 'Live' : 'Demo'}
          <span> mode</span>
          {!live && <b className="login-link">Sign in</b>}
        </button>
        {current && (
          <button
            className="icon-btn save-chat"
            onClick={() => onSave(current.id)}
            aria-label={marked ? 'Unsave chat' : 'Save chat'}
            title={marked ? 'Unsave chat' : 'Save chat'}
            aria-pressed={marked}
          >
            <Bookmark size={18} fill={marked ? 'currentColor' : 'none'} />
          </button>
        )}
        {canExport && (
          <button className="export" onClick={() => open('export')} aria-label="Export">
            <Download size={16} />
            <span>Export</span>
            <ChevronDown size={14} />
          </button>
        )}
      </div>
    </header>
  );
}

export function ChatPicker({
  threads,
  close,
  onSelect,
  mode,
}: {
  threads: Conversation[];
  close: () => void;
  onSelect: (id: string) => void;
  mode: 'saved' | 'search';
}) {
  const [q, query] = useState('');
  const matches = threads.filter((t) => t.title.toLowerCase().includes(q.toLowerCase().trim()));
  return (
    <Modal title={mode === 'search' ? 'Search chats' : 'Saved chats'} onClose={close}>
      <div className="search-box">
        <Search size={18} />
        <input
          autoFocus
          aria-label="Search chat titles"
          placeholder="Search by title"
          value={q}
          onChange={(e) => query(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && matches.length) onSelect(matches[0].id);
          }}
        />
      </div>
      <div className="picker">
        {matches.map((t) => (
          <button key={t.id} onClick={() => onSelect(t.id)}>
            <MessageSquare size={16} />
            <span className="truncate">{t.title}</span>
          </button>
        ))}
        {!matches.length && (
          <p className="fine p-3">
            {mode === 'saved' && !threads.length
              ? 'Bookmark a chat to find it here on this device.'
              : 'No matching chats.'}
          </p>
        )}
      </div>
    </Modal>
  );
}

export function ExportDialog({
  messages,
  title,
  live,
  close,
}: {
  messages: Message[];
  title: string;
  live: boolean;
  close: () => void;
}) {
  const [done, setDone] = useState('');
  const results = messages.filter(
    (m) => m.response_payload?.analytics?.rows.length || m.analytics_result?.rows?.length,
  );
  return (
    <Modal title="Export conversation" onClose={close}>
      <div className="picker">
        <button
          onClick={() => {
            download('meridian-chat.txt', transcript(title, messages, live), 'text/plain;charset=utf-8');
            setDone('text');
          }}
        >
          <FileText size={18} />
          Chat transcript (.txt){done === 'text' && <Check size={16} />}
        </button>
        {results.map((m, i) => {
          const data = m.response_payload?.analytics ?? m.analytics_result!;
          return (
            <button
              key={m.id}
              onClick={() => {
                downloadCsv(data, m.response_payload?.forecast);
                setDone(m.id);
              }}
            >
              <Table2 size={18} />
              Result {i + 1} · {data.metric_name} (.csv){done === m.id && <Check size={16} />}
            </button>
          );
        })}
      </div>
      <p className="fine mt-3">Exports include only messages and results loaded in this chat.</p>
    </Modal>
  );
}
