import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import type { NextRequest, NextResponse } from 'next/server';

const COOKIE = 'bi_session';
const TTL = 8 * 60 * 60;

type Account = {
  username: 'user_a' | 'user_b';
  key: string;
  password: string;
};

function account(username: unknown): Account | null {
  if (username !== 'user_a' && username !== 'user_b') return null;
  const suffix = username.toUpperCase();
  const key = process.env[`BI_API_KEY_${suffix}`];
  const password = process.env[`BI_PASSWORD_${suffix}`];
  if (!key || key.trim().length < 32 || !password?.trim()) return null;
  // FastAPI resolves API keys in order. Duplicate keys would share the first user's history.
  if (process.env.BI_API_KEY_USER_A?.trim() === process.env.BI_API_KEY_USER_B?.trim()) return null;
  return { username, key: key.trim(), password };
}

export function configured() {
  return Boolean(account('user_a') || account('user_b'));
}

function digest(value: string) {
  return createHash('sha256').update(value).digest();
}

export function authenticate(username: unknown, password: unknown) {
  const user = account(username);
  if (typeof password !== 'string') return null;
  return timingSafeEqual(digest(user?.password ?? ''), digest(password)) ? user : null;
}

// Bind each signed cookie to one account and to both of its current credentials.
// Changing either credential revokes the user's outstanding cookies.
function signature(user: Account, token: string) {
  return createHmac('sha256', user.key)
    .update('bi-session-v1\0')
    .update(digest(user.password))
    .update(token)
    .digest('base64url');
}

export function session(request: NextRequest) {
  const cookie = request.cookies.get(COOKIE)?.value;
  if (!cookie) return null;
  const [username, expires, nonce, mac, extra] = cookie.split('.');
  const user = account(username);
  if (!user || !nonce || !mac || extra !== undefined || !(Number(expires) > Date.now())) return null;
  const expected = signature(user, `${username}.${expires}.${nonce}`);
  return timingSafeEqual(digest(expected), digest(mac)) ? user : null;
}

export function setSession(request: NextRequest, response: NextResponse, user: Account | null) {
  let value = '';
  if (user) {
    const token = `${user.username}.${Date.now() + TTL * 1000}.${randomBytes(16).toString('base64url')}`;
    value = `${token}.${signature(user, token)}`;
  }
  response.cookies.set(COOKIE, value, {
    httpOnly: true,
    sameSite: 'strict',
    secure: Boolean(process.env.BI_PUBLIC_HOST) || request.nextUrl.protocol === 'https:',
    path: '/api',
    maxAge: user ? TTL : 0,
  });
  return response;
}
