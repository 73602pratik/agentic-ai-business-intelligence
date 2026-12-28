import { NextResponse } from 'next/server';
import { serviceError } from '../api';
import { failure, json } from './http';

async function forward(upstream: Response, stream: boolean, signal: AbortSignal) {
  if (!upstream.ok) {
    const data = await upstream.json().catch(() => null);
    const detail = serviceError(upstream.status, data?.detail?.code);
    return failure(upstream.status, detail.code, detail.message);
  }
  if (!stream) return json(await upstream.json(), upstream.status);
  const type = upstream.headers.get('content-type')?.split(';')[0].trim().toLowerCase();
  if (type !== 'text/event-stream' || !upstream.body) {
    await upstream.body?.cancel();
    return failure(502, 'INVALID_STREAM', 'The chat service did not start a response.');
  }
  // Keep backpressure and cancellation connected after the initial HTTP response.
  const body = upstream.body.pipeThrough(new TransformStream(), { signal });
  return new NextResponse(body, {
    headers: {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'private, no-store, no-transform',
      'X-Accel-Buffering': 'no',
      'X-Content-Type-Options': 'nosniff',
    },
  });
}

export async function backend(
  path: string,
  key: string,
  signal: AbortSignal,
  method = 'GET',
  body?: Record<string, unknown>,
) {
  const timeout = AbortSignal.timeout(method === 'POST' ? 120_000 : 15_000);
  const combined = AbortSignal.any([signal, timeout]);
  try {
    const base = new URL(process.env.BI_BACKEND_URL || 'http://127.0.0.1:8002');
    if (!['http:', 'https:'].includes(base.protocol) || base.username || base.password) {
      return failure(503, 'CONFIGURATION_ERROR', 'Check the analytics service address.');
    }
    const upstream = await fetch(`${base.origin}/api/v1/${path}`, {
      method,
      headers: { 'Content-Type': 'application/json', 'X-API-Key': key },
      body: body ? JSON.stringify(body) : undefined,
      signal: combined,
      cache: 'no-store',
      redirect: 'error',
    });
    const response = await forward(upstream, path === 'chat/stream', combined);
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
