import { defineConfig } from '@playwright/test';
import { origin, production } from './scripts/live-target.cjs';

export default defineConfig({
  testDir: './tests',
  testMatch: '*.spec.ts',
  timeout: 45000,
  workers: 1,
  use: {
    baseURL: origin,
    channel: process.env.PLAYWRIGHT_CHANNEL || (process.platform === 'win32' ? 'chrome' : undefined),
    viewport: { width: 1440, height: 900 },
  },
  // A deployment check must fail if the Docker frontend is down.
  webServer: production
    ? undefined
    : {
        command: 'npm run start',
        url: origin + '/api/session',
        reuseExistingServer: true,
        timeout: 60000,
      },
});
