import { expect, test } from '@playwright/test';
import { origin, passwordFor } from '../scripts/live-target.cjs';

test('sign in, inspect live workspace and sign out', async ({ page }) => {
  const mode = process.env.BI_LIVE_BROWSER;
  test.skip(mode !== '1' && mode !== 'ready', 'Requires live accounts.');
  const btn = (name: string) => page.getByRole('button', { name, exact: true });
  await page.goto('/');
  expect(new URL(page.url()).origin).toBe(origin);
  await btn('Sign in to live workspace').click();
  await page.getByLabel('Username').fill('user_a');
  await page.getByLabel('Password').fill(passwordFor('user_a'));
  await btn('Sign in').click();
  await expect(btn('Live account')).toBeVisible();
  if (mode === '1') {
    await page.getByTitle('Monthly revenue trends · integration check', { exact: true }).first().click();
    await expect(page.locator('.assistant')).toHaveCount(2);
    await expect(page.locator('.recharts-surface').last()).toBeVisible();
    await btn('Table').last().click();
    await expect(page.getByRole('cell', { name: '£624,032.89' })).toBeVisible();
  }
  await btn('Metric explorer').click();
  await expect(btn('Run query')).toBeVisible();
  const metric = page.getByRole('dialog').getByRole('combobox', { name: 'Metric' });
  await metric.selectOption('customer_retention_rate');
  await expect(metric).toHaveValue('customer_retention_rate');
  await btn('Close').click();
  await btn('Live account').click();
  await btn('Sign out').click();
  await expect(btn('Sign in to live workspace')).toBeVisible();
  await expect(
    page.getByTitle('Monthly revenue trends · integration check', { exact: true }),
  ).toHaveCount(0);
});
