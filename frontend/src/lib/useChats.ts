import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, describeError, request } from './api';
import { initialDemo, readLocal, turn, writeLocal, type Thread } from './conversations';
import { sampleAnswer } from './sample';
import type { ChatResponse, Conversation, Message } from './types';

export function useChats(live: boolean, notify: (text: string) => void) {
  const [threads, setThreads] = useState<Conversation[]>([]);
  const [id, selectId] = useState('');
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(true);
  const [loading, setLoading] = useState(false);
  const [historyError, setHistoryError] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState('');
  const [failed, retry] = useState('');
  const [reloadNeeded, reload] = useState(false);
  const demo = useRef<Thread[]>([]);
  const active = useRef<AbortController | null>(null);
  const current = threads.find((t) => t.id === id);

  const [attempt, refresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const history = live
      ? request<{ conversations: Conversation[] }>('/api/v1/conversations?limit=100', { signal }).then(
          (list) => {
            if (!signal.aborted) setThreads(list.conversations);
          },
        )
      : initialDemo().then((defaults) => {
          if (signal.aborted) return;
          const saved = readLocal<Thread[]>('demo-v1', []);
          const conversations = [...saved, ...defaults.filter((t) => !saved.some((s) => s.id === t.id))];
          demo.current = conversations;
          setThreads(conversations);
          selectId(conversations[0].id);
          setMessages(conversations[0].messages);
        });
    history
      .catch((e) => {
        if (!signal.aborted) setHistoryError(describeError(e));
      })
      .finally(() => {
        if (!signal.aborted) setBusy(false);
      });
    return () => {
      controller.abort();
      active.current?.abort();
    };
  }, [live, attempt]);

  function retryHistory() {
    setBusy(true);
    setHistoryError('');
    refresh((value) => value + 1);
  }

  const select = useCallback(
    async (next: string) => {
      active.current?.abort();
      const c = new AbortController();
      active.current = c;
      selectId(next);
      setPending('');
      setMessages([]);
      setLoading(false);
      setError('');
      retry('');
      reload(false);
      if (!next) return;
      if (!live) {
        setMessages(demo.current.find((t) => t.id === next)?.messages || []);
        return;
      }
      setLoading(true);
      try {
        const data = await request<{ messages: Message[] }>(
          `/api/v1/conversations/${next}/messages?limit=100`,
          { signal: c.signal },
        );
        if (!c.signal.aborted) setMessages(data.messages);
      } catch (e) {
        if (!c.signal.aborted) {
          setError(describeError(e));
          reload(true);
        }
      } finally {
        if (!c.signal.aborted) setLoading(false);
      }
    },
    [live],
  );

  async function ask(question: string) {
    if (pending || loading || busy || reloadNeeded || !question.trim()) return;
    const c = new AbortController();
    active.current = c;
    const signal = c.signal;
    const now = new Date().toISOString();
    setError('');
    retry('');
    setPending(question);
    let conversation = current;
    try {
      if (!conversation) {
        const title = question.replace(/\s+/g, ' ').slice(0, 100);
        conversation = live
          ? await request<Conversation>('/api/v1/conversations', {
              method: 'POST',
              body: JSON.stringify({ title }),
              signal,
            })
          : { id: crypto.randomUUID(), title, created_at: now, updated_at: now };
        if (signal.aborted) return;
        const newThread = conversation;
        setThreads((items) => [newThread, ...items].slice(0, 100));
        selectId(conversation.id);
      }
      const reply = live
        ? await request<ChatResponse>('/api/v1/chat', {
            method: 'POST',
            body: JSON.stringify({ question, conversation_id: conversation.id }),
            signal,
          })
        : await sampleAnswer(
            question,
            messages.findLast((m) => m.response_payload?.analytics)?.response_payload ?? undefined,
          );
      if (signal.aborted) return;
      const updated = [...messages, ...turn(question, reply, now)].slice(-100);
      const entry = { ...conversation, updated_at: now };
      setMessages(updated);
      setThreads((items) => [entry, ...items.filter((t) => t.id !== entry.id)].slice(0, 100));
      if (!live) {
        demo.current = [
          { ...entry, messages: updated },
          ...demo.current.filter((t) => t.id !== entry.id),
        ].slice(0, 100);
        const changed = demo.current.filter(
          (t) => !t.id.startsWith('example-') || t.messages.length > 2,
        );
        if (!writeLocal('demo-v1', changed))
          notify('Browser storage full. This chat is only available in this tab.');
      }
    } catch (e) {
      if (signal.aborted) return;
      setError(describeError(e));
      retry(question);
      if (conversation && (!(e instanceof ApiError) || [409, 404, 504].includes(e.status))) reload(true);
    } finally {
      if (!signal.aborted) setPending('');
    }
  }

  function stop() {
    active.current?.abort();
    setPending('');
    if (live) {
      setError('Stopped waiting. The server may still finish this question. Reopen the chat to check.');
      if (id) reload(true);
    }
  }
  return {
    threads,
    current,
    messages,
    busy,
    loading,
    pending,
    error,
    failed,
    reloadNeeded,
    historyError,
    load: retryHistory,
    select,
    ask,
    stop,
  };
}
