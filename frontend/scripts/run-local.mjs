// Start FastAPI and Next.js together from the frontend directory.
import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { parseEnv } from 'node:util';
import { setTimeout as wait } from 'node:timers/promises';
import { resolve } from 'node:path';

const mode = process.argv[2];
if (!['dev', 'start'].includes(mode)) throw Error('Choose dev or start.');
const python = resolve(
  '../backend/.venv',
  process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python',
);
if (!existsSync(python)) throw Error('The backend Python virtual environment is missing.');
if (!existsSync('.env.local')) throw Error('Run npm run setup:local first.');
const local = parseEnv(readFileSync('.env.local', 'utf8'));
const origin = 'http://127.0.0.1:8000';
if (local.BI_BACKEND_URL !== origin) {
  throw Error(
    'The full stack command expects BI_BACKEND_URL=' + origin + '. For Docker, run the frontend alone.',
  );
}

// Check both ports before starting either service. A health response from an
// existing API must never be mistaken for the child this launcher starts.
for (const port of [3000, 8000]) {
  const probe = createServer();
  try {
    await new Promise((resolve, reject) => {
      probe.once('error', reject);
      probe.listen(port, '127.0.0.1', () => probe.close(resolve));
    });
  } catch (error) {
    if (error.code !== 'EADDRINUSE') throw error;
    console.error(`Port ${port} is already in use. No new services were started.`);
    console.error('If Meridian is running, open http://127.0.0.1:3000 or stop it with Ctrl+C first.');
    process.exit(1);
  }
}

const children = new Set();
let stopping = false;
function stop(code) {
  if (stopping) return;
  stopping = true;
  for (const child of children) child.kill('SIGTERM');
  process.exitCode = code;
}
for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, () => stop(0));
function run(program, args) {
  const child = spawn(program, args, { stdio: 'inherit', windowsHide: true });
  children.add(child);
  child.once('error', (e) => {
    console.error(e.message);
    stop(1);
  });
  child.once('exit', (code) => {
    children.delete(child);
    stop(code ?? 1);
  });
}

run(python, [
  '-B',
  '-m',
  'uvicorn',
  'app.main:app',
  '--no-access-log',
  '--app-dir',
  '../backend',
  '--host',
  '127.0.0.1',
  '--port',
  '8000',
]);
for (let tries = 0; !stopping; tries++) {
  if (tries === 90) {
    console.error('FastAPI did not start on port 8000.');
    stop(1);
    break;
  }
  await wait(500);
  try {
    const res = await fetch(origin + '/api/v1/health', { signal: AbortSignal.timeout(1000) });
    if (!stopping && res.ok && (await res.json()).status === 'healthy') {
      run(process.execPath, [
        'node_modules/next/dist/bin/next',
        mode,
        '--hostname',
        '127.0.0.1',
        '--port',
        '3000',
      ]);
      break;
    }
  } catch {
    /* Wait until Python has loaded the application. */
  }
}
