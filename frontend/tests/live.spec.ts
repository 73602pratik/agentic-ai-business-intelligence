import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { parseEnv } from 'node:util';

test('sign in, open persisted analysis, inspect metrics, sign out', async ({ page }) => {
  test.skip(process.env.BI_LIVE_BROWSER !== '1', 'Requires local accounts and npm run check:live.');
  const env = parseEnv(readFileSync('.env.local', 'utf8'));
  const btn = (name: string) => page.getByRole('button', { name, exact: true });
  if (!env.BI_PASSWORD_USER_A) throw Error('Missing local user_a password');
  await page.goto('/');
  await btn('Sign in to live workspace').click();
  await page.getByLabel('Username').fill('user_a');
  await page.getByLabel('Password').fill(env.BI_PASSWORD_USER_A);
  await btn('Sign in').click();
  await expect(btn('Live account')).toBeVisible();
  await page.getByTitle('Monthly revenue trends · integration check', { exact: true }).first().click();
  await expect(page.locator('.assistant')).toHaveCount(2);
  await expect(page.locator('.recharts-surface').last()).toBeVisible();
  await btn('Table').last().click();
  await expect(page.getByRole('cell', { name: '£624,032.89' })).toBeVisible();
  await btn('Metric explorer').click();
  await expect(btn('Run query')).toBeVisible();
  await btn('Close').click();
  await btn('Live account').click();
  await btn('Sign out').click();
  await expect(btn('Sign in to live workspace')).toBeVisible();
  await expect(
    page.getByTitle('Monthly revenue trends · integration check', { exact: true }),
  ).toHaveCount(0);
});
