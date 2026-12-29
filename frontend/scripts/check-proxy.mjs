// Exercise the loopback origin without sending credentials to a public DNS name.
import assert from 'node:assert/strict';
import { request } from 'node:http';
import { readFileSync } from 'node:fs';
import { parseEnv } from 'node:util';

const file = parseEnv(readFileSync(new URL('../../.env.production', import.meta.url), 'utf8'));
const host = process.env.BI_PUBLIC_HOST || file.BI_PUBLIC_HOST;
const port = process.env.MERIDIAN_PORT || file.MERIDIAN_PORT || '3000';
assert.ok(host && /^[a-z0-9.-]+$/.test(host) && host.includes('.'), 'Set BI_PUBLIC_HOST to a hostname');

function login(target, origin, password = '') {
  return new Promise((resolve, reject) => {
    const req = request({
      hostname: '127.0.0.1', port, path: '/api/session', method: 'POST',
      headers: { Host: target, Origin: origin, 'Content-Type': 'application/json' },
      signal: AbortSignal.timeout(20000),
    }, (res) => {
      res.resume();
      resolve(res);
    });
    req.on('error', reject);
    req.end(JSON.stringify({ username: 'user_a', password }));
  });
}

const origin = 'https://' + host;
assert.equal((await login('unexpected.invalid', origin)).statusCode, 403);
assert.equal((await login(host, 'http://' + host)).statusCode, 403);
assert.equal((await login(host, 'https://unexpected.invalid')).statusCode, 403);
assert.ok(file.BI_PASSWORD_USER_A, 'Missing production password');
const response = await login(host, origin, file.BI_PASSWORD_USER_A);
assert.equal(response.statusCode, 200, 'Proxy sign-in failed');
const cookie = response.headers['set-cookie']?.find(value => value.startsWith('bi_session='));
for (const flag of ['Secure', 'HttpOnly', 'SameSite=strict']) {
  assert.ok(cookie?.split(/;\s*/).includes(flag), 'Missing cookie attribute ' + flag);
}
console.log('Loopback proxy checks passed. Verify external TLS and identity separately.');
