import { useCallback, useEffect, useRef, useState } from 'react';
import { createConversationHistory, describeError, request, streamChat } from './api';
import {
  hasSavedAnswer,
  initialDemo,
  readLocal,
  requestIdFor,
  turn,
  writeLocal,
  type Thread,
} from './conversations';
import { sampleAnswer } from './sample';
import type { ChatResponse, Conversation, Message, Rating } from './types';

type Attempt = { question: string; requestId: string; reason: string };
type Failure = { message: string; question?: string; reopen?: boolean };

export function useChats(live: boolean, notify: (text: string) => void) {
  const [threads, setThreads] = useState<Conversation[]>([]);
  const [id, selectId] = useState('');
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(true);
  const [loading, setLoading] = useState('');
  const [historyError, setHistoryError] = useState('');
  const [failure, setFailure] = useState<Failure>();
  const [pending, setPending] = useState('');
  const [stage, setStage] = useState('');
  const [history] = useState(createConversationHistory);
  // A disconnected stream can still finish on the server. Keep prompts only in this session.
  const attempts = useRef(new Map<string, Attempt>());
  const demo = useRef<Thread[]>([]);
  const active = useRef<AbortController | null>(null);
  const current = threads.find((t) => t.id === id);

  const [historyVersion, refresh] = useState(0);
  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const list = live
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
    list
      .catch((e) => {
        if (!signal.aborted) setHistoryError(describeError(e));
      })
      .finally(() => {
        if (!signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [live, historyVersion]);

  function retryHistory() {
    setBusy(true);
    setHistoryError('');
    refresh((value) => value + 1);
  }

  const persistDemo = useCallback(
    (thread: Thread) => {
      demo.current = [thread, ...demo.current.filter((t) => t.id !== thread.id)].slice(0, 100);
      const changed = demo.current.filter(
        (t) => !t.id.startsWith('example-') || t.messages.length > 2 || t.messages.some((m) => m.rating),
      );
      if (!writeLocal('demo-v1', changed))
        notify('Browser storage full. Changes are only available in this tab.');
    },
    [notify],
  );

  const rate = useCallback(
    async (messageId: string, rating: Rating) => {
      if (!current) return;
      const update = (items: Message[], value: Rating) =>
        items.map((message) => (message.id === messageId ? { ...message, rating: value } : message));
      if (!live) {
        const updated = update(messages, rating);
        setMessages(updated);
        persistDemo({ ...current, messages: updated });
        return;
      }
      const saved = await history.rate(current.id, messageId, rating);
      setMessages((items) => update(items, saved.rating));
    },
    [current, history, live, messages, persistDemo],
  );

  const select = useCallback(
    async (next: string) => {
      active.current?.abort();
      const c = new AbortController();
      active.current = c;
      selectId(next);
      setPending('');
      setMessages([]);
      setLoading('');
      setFailure(undefined);
      if (!next) return;
      if (!live) {
        setMessages(demo.current.find((t) => t.id === next)?.messages || []);
        return;
      }
      const attempt = attempts.current.get(next);
      setLoading(attempt ? 'Checking for a saved answer…' : 'Loading chat…');
      try {
        const latest = await history.messages(next, c.signal);
        if (c.signal.aborted) return;
        setMessages(latest);
        if (attempt) {
          if (hasSavedAnswer(latest, attempt.requestId)) {
            attempts.current.delete(next);
            notify('Your answer was saved.');
          } else {
            setFailure({ question: attempt.question, message: attempt.reason });
          }
        }
      } catch (e) {
        if (!c.signal.aborted) {
          setFailure({ message: describeError(e), question: attempt?.question, reopen: true });
        }
      } finally {
        if (!c.signal.aborted) setLoading('');
      }
    },
    [live, notify, history],
  );

  async function ask(question: string) {
    if (pending || loading || busy || failure?.reopen || !question.trim()) return;
    const c = new AbortController();
    active.current = c;
    const signal = c.signal;
    const now = new Date().toISOString();
    setFailure(undefined);
    setPending(question);
    setStage('connecting');
    let conversation = current;
    let reply: ChatResponse;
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
      if (live) {
        const attempt = attempts.current.get(conversation.id);
        const requestId = requestIdFor(question, attempt);
        if (attempt) {
          // An answer may have arrived since the first history check. Never replay automatically.
          setStage('checking');
          const latest = await history.messages(conversation.id, signal);
          if (signal.aborted) return;
          setMessages(latest);
          if (hasSavedAnswer(latest, requestId)) {
            attempts.current.delete(conversation.id);
            notify('Your answer was saved.');
            return;
          }
          setStage('connecting');
        }
        attempts.current.set(conversation.id, {
          question,
          requestId,
          reason: 'Stopped waiting. The server may still finish your question.',
        });
        reply = await streamChat(question, conversation.id, requestId, signal, (next) => {
          if (!signal.aborted) setStage(next);
        });
      } else {
        reply = await sampleAnswer(
          question,
          messages.findLast((m) => m.response_payload?.analytics)?.response_payload ?? undefined,
        );
      }
      if (signal.aborted) return;
      attempts.current.delete(conversation.id);
      const pair = turn(question, reply, now);
      const entry = { ...conversation, updated_at: now };
      setMessages((items) => [...items, ...pair].slice(-100));
      setThreads((items) => [entry, ...items.filter((t) => t.id !== entry.id)].slice(0, 100));
      if (!live) {
        persistDemo({ ...entry, messages: [...messages, ...pair].slice(-100) });
      }
    } catch (e) {
      if (signal.aborted) return;
      const attempt = conversation && attempts.current.get(conversation.id);
      if (attempt && conversation && attempt.question === question) {
        attempt.reason = describeError(e);
        await select(conversation.id);
      } else {
        setFailure({ message: describeError(e), question });
      }
    } finally {
      if (!signal.aborted) setPending('');
    }
  }

  function stop() {
    active.current?.abort();
    setPending('');
    if (id && attempts.current.get(id)?.question === pending) {
      void select(id);
    } else {
      setFailure({ message: 'Stopped before sending your question.', question: pending });
    }
  }
  return {
    threads,
    current,
    messages,
    busy,
    loading,
    pending,
    stage,
    error: failure?.message,
    failed: failure?.question,
    reloadNeeded: !!failure?.reopen,
    historyError,
    load: retryHistory,
    select,
    ask,
    stop,
    rate,
  };
}
