import { randomBytes } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { parseEnv } from 'node:util';

const useStaging = process.argv.includes('--staging');
const env = parseEnv(readFileSync(useStaging ? '../backend/.env.staging' : '../backend/.env', 'utf8'));
const lines = ['BI_BACKEND_URL=http://127.0.0.1:' + (useStaging ? '8002' : '8000')];
for (const suffix of ['USER_A', 'USER_B']) {
  const key = env['API_KEY_' + suffix];
  if (!key || key.length < 32 || /[\r\n"]/.test(key)) {
    throw new Error('Check the backend key for ' + suffix);
  }
  lines.push(
    'BI_API_KEY_' + suffix + '="' + key.replaceAll('$', '\\$') + '"',
    'BI_PASSWORD_' + suffix + '=' + randomBytes(21).toString('base64url'),
  );
}
writeFileSync('.env.local', lines.join('\n') + '\n', { flag: 'wx', mode: 0o600 });
console.log('Created frontend/.env.local with two private local sign-in passwords.');
