import type { ChatResponse, Message, Rating } from './types';

// Both the HTTP proxy and streamed error events use this fixed vocabulary.
// Never display exception text, request bodies or validation inputs from FastAPI.
const errors: Record<string, string> = {
  UNAUTHORIZED: 'The workspace rejected this account. Please sign in again.',
  CONVERSATION_NOT_FOUND: 'This conversation could not be found.',
  MESSAGE_NOT_FOUND: 'This answer could not be found. Reopen the chat and try again.',
  CONVERSATION_CONFLICT: 'This conversation changed while your question was being processed.',
  CONVERSATION_STORAGE_ERROR: 'Conversation history is temporarily unavailable.',
  ANALYTICS_EXECUTION_FAILED: 'The data warehouse could not run this query. Try again later.',
  INVALID_LLM_OUTPUT: "The assistant couldn't interpret this question. Try rephrasing it.",
  LLM_EXECUTION_FAILED: 'The assistant is temporarily unavailable. Try again later.',
  UNSUPPORTED_METRIC: 'Choose a metric from the catalog.',
  UNSUPPORTED_REQUEST: 'Ask a read-only question about retail sales, products or customers.',
  CHAT_FAILED: 'The assistant could not complete this request.',
};

export function serviceError(status: number, code: unknown) {
  if (typeof code === 'string' && Object.hasOwn(errors, code)) return { code, message: errors[code] };
  if (status === 422) return { code: 'VALIDATION_ERROR', message: 'Check your input and try again.' };
  if (status === 429) return { code: 'RATE_LIMITED', message: 'Please wait a moment before retrying.' };
  return { code: 'BACKEND_ERROR', message: 'The analytics service could not complete this request.' };
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public requestId: string | null,
  ) {
    super(message);
  }
}

function fail(url: string, status: number, message: string, id: string | null): never {
  if (status === 401 && url.startsWith('/api/v1/') && typeof window !== 'undefined') {
    window.dispatchEvent(new Event('session-expired'));
  }
  throw new ApiError(message, status, id);
}

async function readJson<T>(url: string, response: Response): Promise<T> {
  const data = await response.json().catch(() => null);
  if (!response.ok || data == null) {
    fail(
      url,
      response.status,
      data?.detail?.message || 'Could not load your data. Please try again.',
      response.headers.get('x-request-id'),
    );
  }
  return data as T;
}

export async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(url, {
    cache: 'no-store',
    ...options,
    headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
  });
  return readJson<T>(url, response);
}

/** Keep a chat's history reads in sync with its feedback writes within this workspace. */
export function createConversationHistory() {
  const writes = new Map<string, Promise<void>>();
  return {
    rate(id: string, messageId: string, rating: Rating) {
      const save = request<{ rating: Rating }>(
        `/api/v1/conversations/${id}/messages/${messageId}/feedback`,
        { method: 'PUT', body: JSON.stringify({ rating }) },
      );
      // Reopening waits for all votes on this thread. A rejected vote still permits a fresh read.
      writes.set(
        id,
        Promise.allSettled([writes.get(id), save]).then(() => {}),
      );
      return save;
    },
    async messages(id: string, signal: AbortSignal) {
      for (;;) {
        const pending = writes.get(id);
        if (pending) await pending;
        signal.throwIfAborted();
        const data = await request<{ messages: Message[] }>(
          `/api/v1/conversations/${id}/messages?limit=100`,
          { signal },
        );
        // A vote can also start while a retry is fetching the old history.
        if (writes.get(id) === pending) return data.messages;
      }
    },
  };
}

// A frame can straddle network chunks, including the bytes of a Unicode character.
async function* frames(body: NonNullable<Response['body']>, signal: AbortSignal) {
  const reader = body.pipeThrough(new TextDecoderStream(), { signal }).getReader();
  let pending = '';
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const chunks = (pending + value).split(/\r?\n\r?\n/);
      pending = chunks.pop()!;
      for (const chunk of chunks) {
        signal.throwIfAborted();
        const lines = chunk.split(/\r?\n/);
        const event = lines
          .find((line) => line.startsWith('event:'))
          ?.slice(6)
          .trim();
        if (!event || !['progress', 'result', 'error'].includes(event)) continue;
        const data = lines.filter((line) => line.startsWith('data:')).map((line) => line.slice(5));
        yield { event, data: JSON.parse(data.join('\n')) };
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export async function streamChat(
  question: string,
  conversationId: string,
  clientRequestId: string,
  signal: AbortSignal,
  onProgress: (stage: string) => void,
): Promise<ChatResponse> {
  const url = '/api/v1/chat/stream';
  const timeout = AbortSignal.timeout(120_000);
  const combined = AbortSignal.any([signal, timeout]);
  let id: string | null = null;
  try {
    const response = await fetch(url, {
      method: 'POST',
      cache: 'no-store',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify({
        question,
        conversation_id: conversationId,
        client_request_id: clientRequestId,
      }),
      signal: combined,
    });
    id = response.headers.get('x-request-id');
    if (!response.ok) return await readJson<never>(url, response);
    if (!response.body || !response.headers.get('content-type')?.startsWith('text/event-stream')) {
      await response.body?.cancel();
      throw new Error();
    }
    for await (const { event, data } of frames(response.body, combined)) {
      if (event === 'error') {
        const status =
          Number.isInteger(data?.status) && data.status >= 400 && data.status <= 599 ? data.status : 500;
        fail(url, status, serviceError(status, data?.code).message, id);
      }
      if (event === 'progress' && typeof data?.stage === 'string') onProgress(data.stage);
      if (event === 'result') {
        if (
          !['success', 'no_data', 'clarification', 'unsupported'].includes(data?.status) ||
          data.conversation_id !== conversationId ||
          data.client_request_id !== clientRequestId ||
          typeof data.message_id !== 'string' ||
          !data.message_id ||
          typeof data?.answer !== 'string' ||
          typeof data?.question !== 'string' ||
          typeof data?.selected_agent !== 'string' ||
          typeof data?.routing_reason !== 'string'
        )
          break;
        return data as ChatResponse;
      }
    }
  } catch (error) {
    signal.throwIfAborted();
    if (error instanceof ApiError) throw error;
    if (timeout.aborted) throw new ApiError('The analytics service took too long.', 504, id);
  }
  throw new ApiError('The chat connection was interrupted.', 502, id);
}

export function describeError(error: unknown) {
  if (error instanceof ApiError) {
    return error.message + (error.requestId ? ` Reference ${error.requestId}` : '');
  }
  return 'Could not reach the workspace. Check your connection and try again.';
}
