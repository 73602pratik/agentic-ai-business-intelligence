import { randomBytes } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { parseEnv } from 'node:util';

function writePrivateConfig(path, lines) {
  try {
    writeFileSync(path, lines.join('\n') + '\n', { flag: 'wx', mode: 0o600 });
  } catch (error) {
    if (error.code !== 'EEXIST') throw error;
    console.error(`${path} already exists. Your configuration was left unchanged.`);
    process.exit(1);
  }
}

const useStaging = process.argv.includes('--staging');
if (process.argv.includes('--production')) {
  if (useStaging) throw new Error('Choose staging or production.');
  // Generate independent credentials without reading either private local environment.
  const config = [
    '# Private Compose environment. Supply all four Databricks settings before starting.',
    'DATABRICKS_SERVER_HOSTNAME=',
    'DATABRICKS_HTTP_PATH=',
    'LLM_DATABRICKS_ENDPOINT=',
    'DATABRICKS_TOKEN=',
    '',
    'POSTGRES_PASSWORD=' + randomBytes(32).toString('hex'),
    ...['USER_A', 'USER_B'].flatMap((user) => [
      'API_KEY_' + user + '=' + randomBytes(32).toString('hex'),
      'BI_PASSWORD_' + user + '=' + randomBytes(24).toString('base64url'),
    ]),
  ];
  writePrivateConfig('../.env.production', config);
  console.log('Created ../.env.production. Fill in the Databricks settings before deployment.');
  process.exit(0);
}

const env = parseEnv(readFileSync(useStaging ? '../backend/.env.staging' : '../backend/.env', 'utf8'));
if (env.API_KEY_USER_A?.trim() === env.API_KEY_USER_B?.trim()) {
  throw new Error('Configure two distinct backend API keys before setup.');
}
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
writePrivateConfig('.env.local', lines);
console.log('Created frontend/.env.local with two private local sign-in passwords.');
