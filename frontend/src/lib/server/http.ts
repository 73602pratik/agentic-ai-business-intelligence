import { NextRequest, NextResponse } from 'next/server';

export function json(data: unknown, status = 200) {
  return NextResponse.json(data, {
    status,
    headers: { 'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff' },
  });
}

export function failure(status: number, code: string, message: string) {
  return json({ detail: { code, message } }, status);
}

export function isSameOrigin(request: NextRequest) {
  const site = request.headers.get('sec-fetch-site');
  if (site && site !== 'same-origin') return false;

  // Next.js can normalise loopback addresses to localhost. Use the original
  // Host header to accept the same URL the browser actually opened.
  const origin = request.headers.get('origin');
  const publicHost = process.env.BI_PUBLIC_HOST;
  if (publicHost) {
    if (request.headers.get('host') !== publicHost) return false;
    return origin === null ? request.method === 'GET' : origin === `https://${publicHost}`;
  }
  if (!origin) return request.method === 'GET';
  const host = request.headers.get('host') ?? request.nextUrl.host;
  return origin === `${request.nextUrl.protocol}//${host}`;
}

export function forbidden() {
  return failure(403, 'FORBIDDEN', 'Open the workspace on its own site and try again.');
}

// 2,000 Unicode characters fit comfortably. Limit chunked requests too.
export async function readBody(request: NextRequest): Promise<Record<string, unknown> | null> {
  const contentType = request.headers.get('content-type')?.split(';')[0].trim().toLowerCase();
  if (contentType !== 'application/json' || !request.body) return null;
  const reader = request.body.getReader();
  const buffer = Buffer.alloc(16_384);
  let offset = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      if (value.length > buffer.length - offset) {
        await reader.cancel();
        return null;
      }
      buffer.set(value, offset);
      offset += value.length;
    }
    const result = JSON.parse(buffer.toString('utf8', 0, offset));
    return result && typeof result === 'object' && !Array.isArray(result) ? result : null;
  } catch {
    return null;
  } finally {
    reader.releaseLock();
  }
}
