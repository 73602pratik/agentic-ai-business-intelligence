import { failure, json } from './http';

// Never relay exception text, request bodies or validation inputs from FastAPI.
const errors: Record<string, string> = {
  UNAUTHORIZED: 'The workspace rejected this account. Please sign in again.',
  CONVERSATION_NOT_FOUND: 'This conversation could not be found.',
  CONVERSATION_CONFLICT: 'This conversation has changed. Reopen it before trying again.',
  CONVERSATION_STORAGE_ERROR: 'Conversation history is temporarily unavailable.',
  ANALYTICS_EXECUTION_FAILED: 'The data warehouse could not run this query. Try again later.',
  INVALID_LLM_OUTPUT: "The assistant couldn't interpret this question. Try rephrasing it.",
  LLM_EXECUTION_FAILED: 'The assistant is temporarily unavailable. Try again later.',
  UNSUPPORTED_METRIC: 'Choose a metric from the catalog.',
};

function upstreamError(status: number, code: unknown) {
  if (typeof code === 'string' && Object.hasOwn(errors, code)) {
    return failure(status, code, errors[code]);
  }
  if (status === 422) return failure(422, 'VALIDATION_ERROR', 'Check your input and try again.');
  if (status === 429) return failure(429, 'RATE_LIMITED', 'Please wait a moment before retrying.');
  return failure(status, 'BACKEND_ERROR', 'The analytics service could not complete this request.');
}

export async function backend(
  path: string,
  key: string,
  signal: AbortSignal,
  body?: Record<string, unknown>,
) {
  const timeout = AbortSignal.timeout(body ? 120_000 : 15_000);
  try {
    const base = new URL(process.env.BI_BACKEND_URL || 'http://127.0.0.1:8002');
    if (!['http:', 'https:'].includes(base.protocol) || base.username || base.password) {
      return failure(503, 'CONFIGURATION_ERROR', 'Check the analytics service address.');
    }
    const upstream = await fetch(`${base.origin}/api/v1/${path}`, {
      method: body ? 'POST' : 'GET',
      headers: { 'Content-Type': 'application/json', 'X-API-Key': key },
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.any([signal, timeout]),
      cache: 'no-store',
      redirect: 'error',
    });
    const data = await upstream.json();
    const response = upstream.ok
      ? json(data, upstream.status)
      : upstreamError(upstream.status, data?.detail?.code);
    for (const header of ['x-request-id', 'x-response-time-ms']) {
      const value = upstream.headers.get(header);
      if (value) response.headers.set(header, value);
    }
    return response;
  } catch {
    if (timeout.aborted) return failure(504, 'TIMEOUT', 'The analytics service took too long.');
    if (signal.aborted) return failure(499, 'CANCELLED', 'Request cancelled.');
    return failure(502, 'OFFLINE', 'Unable to reach the analytics service. Check the connection.');
  }
}
