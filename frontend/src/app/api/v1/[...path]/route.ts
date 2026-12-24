import type { NextRequest } from 'next/server';
import { backend } from '@/lib/server/backend';
import { failure, forbidden, isSameOrigin, readBody } from '@/lib/server/http';
import { session, setSession } from '@/lib/server/session';

const conversation = /^conversations\/[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}(?:\/messages)?$/i;
const reads = new Set(['health', 'health/ready', 'analytics/metrics', 'conversations']);
const writes = new Set(['chat', 'conversations', 'analytics/query']);
type Context = { params: Promise<{ path: string[] }> };

async function handler(request: NextRequest, { params }: Context) {
  if (!isSameOrigin(request)) return forbidden();
  const user = session(request);
  if (!user) return failure(401, 'UNAUTHORIZED', 'Sign in to access live data.');

  const { path } = await params;
  const route = path.join('/');
  const write = request.method === 'POST';
  const allowed = write ? writes.has(route) : reads.has(route) || conversation.test(route);
  if (!allowed || path.some((segment) => segment.includes('/'))) {
    return failure(404, 'NOT_FOUND', 'Unknown analytics endpoint.');
  }

  const query = request.nextUrl.searchParams;
  let suffix = '';
  if (query.size) {
    const limit = query.get('limit') ?? '';
    const list = !write && (route === 'conversations' || route.endsWith('/messages'));
    if (!list || query.size !== 1 || !/^(?:[1-9]\d?|100)$/.test(limit)) {
      return failure(422, 'INVALID_QUERY', 'Only a list limit from 1 to 100 is supported.');
    }
    suffix = `?limit=${limit}`;
  }

  const body = write ? await readBody(request) : undefined;
  if (body === null) return failure(400, 'INVALID_REQUEST', 'Send a JSON object up to 16 KB.');
  const result = await backend(route + suffix, user.key, request.signal, body);
  if (result.status === 401) setSession(request, result, null);
  return result;
}

export { handler as GET, handler as POST };
