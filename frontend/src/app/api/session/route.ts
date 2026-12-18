import type { NextRequest } from 'next/server';
import { backend } from '@/lib/server/backend';
import { failure, forbidden, isSameOrigin, json, readBody } from '@/lib/server/http';
import { authenticate, configured, session, setSession } from '@/lib/server/session';

export function GET(request: NextRequest) {
  if (!isSameOrigin(request)) return forbidden();
  return json({ configured: configured(), user: session(request)?.username ?? null });
}

// Bounded per-process throttling for these two local accounts.
const failures = { user_a: [] as number[], user_b: [] as number[] };

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) return forbidden();
  if (!configured()) return failure(503, 'NOT_CONFIGURED', 'Live access is not configured.');
  const body = await readBody(request);
  if (!body) return failure(400, 'INVALID_REQUEST', 'Enter a username and password.');
  const { username, password } = body;
  if (username === 'user_a' || username === 'user_b') {
    failures[username] = failures[username].filter((time) => time > Date.now() - 60_000);
    if (failures[username].length >= 10) {
      return failure(429, 'RATE_LIMITED', 'Too many attempts. Please wait a minute.');
    }
  }
  const user = authenticate(username, password);
  if (!user) {
    if (username === 'user_a' || username === 'user_b') failures[username].push(Date.now());
    return failure(401, 'INVALID_CREDENTIALS', 'Incorrect username or password.');
  }
  const check = await backend('conversations?limit=1', user.key, request.signal);
  if (check.status === 401 || check.status === 403) {
    return failure(503, 'ACCOUNT_UNAVAILABLE', 'Check the server configuration for this account.');
  }
  if (!check.ok) return check;
  failures[user.username] = [];
  return setSession(request, json({ configured: true, user: user.username }), user);
}

export function DELETE(request: NextRequest) {
  if (!isSameOrigin(request)) return forbidden();
  return setSession(request, json({ configured: configured(), user: null }), null);
}
