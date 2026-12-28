import type { NextRequest } from 'next/server';
import { backend } from '@/lib/server/backend';
import { failure, forbidden, isSameOrigin, readBody } from '@/lib/server/http';
import { session, setSession } from '@/lib/server/session';

const uuid = /^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i;
const reads = new Set(['health', 'health/ready', 'analytics/metrics', 'conversations']);
const posts = new Set(['chat', 'chat/stream', 'conversations', 'analytics/query']);
type Context = { params: Promise<{ path: string[] }> };

function allowed(method: string, path: string[]) {
  if (path.some((part) => part.includes('/'))) return false;
  const route = path.join('/');
  if (method === 'POST') return posts.has(route);
  if (method === 'GET' && reads.has(route)) return true;
  if (path[0] !== 'conversations' || !uuid.test(path[1])) return false;
  if (method === 'GET') return path.length === 2 || (path.length === 3 && path[2] === 'messages');
  return (
    method === 'PUT' &&
    path.length === 5 &&
    path[2] === 'messages' &&
    uuid.test(path[3]) &&
    path[4] === 'feedback'
  );
}

async function handler(request: NextRequest, { params }: Context) {
  if (!isSameOrigin(request)) return forbidden();
  const user = session(request);
  if (!user) return failure(401, 'UNAUTHORIZED', 'Sign in to access live data.');

  const { path } = await params;
  const route = path.join('/');
  const write = request.method !== 'GET';
  if (!allowed(request.method, path)) {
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
  if (
    request.method === 'PUT' &&
    (!body ||
      Object.keys(body).length !== 1 ||
      (body.rating !== 'up' && body.rating !== 'down' && body.rating !== null))
  ) {
    return failure(422, 'INVALID_RATING', 'Choose a thumbs up, thumbs down or clear your rating.');
  }
  const result = await backend(route + suffix, user.key, request.signal, request.method, body);
  if (result.status === 401) setSession(request, result, null);
  return result;
}

export { handler as GET, handler as POST, handler as PUT };
