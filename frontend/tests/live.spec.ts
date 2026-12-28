import { expect, test } from '@playwright/test';
import { origin, passwordFor, production } from '../scripts/live-target.cjs';

test('stream an answer, rate it and reopen the saved chat', async ({ page }, info) => {
  test.skip(process.env.BI_LIVE_BROWSER !== 'stream', 'Opt-in warehouse and persistence test.');
  test.setTimeout(150_000);
  const question = 'Show repeat customers in 2011.';
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  await page.goto('/');
  await button('Sign in to live workspace').click();
  await page.getByLabel('Username').fill('user_a');
  const password = (!production && process.env.BI_TEST_PASSWORD_USER_A) || passwordFor('user_a');
  await page.getByLabel('Password').fill(password);
  await button('Sign in').click();
  await expect(button('Live account')).toBeVisible();
  await button('New chat').click();
  await page.getByLabel('Ask a question').fill(question);
  const stream = page.waitForResponse('**/api/v1/chat/stream', { timeout: 125_000 });
  await button('Send question').click();
  expect((await stream).headers()['content-type']).toContain('text/event-stream');
  // Fast results can arrive before the browser paints the intermediate status.
  await expect(page.locator('.thinking, .result-card').first()).toContainText(/warehouse|answer|2,717/, {
    timeout: 125_000,
  });
  await expect(page.locator('.result-card')).toContainText('2,717', { timeout: 125_000 });
  await button('Helpful').click();
  await expect(button('Helpful')).toHaveAttribute('aria-pressed', 'true');
  await page.reload();
  await page.getByTitle(question, { exact: true }).first().click();
  await expect(button('Helpful')).toHaveAttribute('aria-pressed', 'true');
  await button('Not helpful').click();
  await expect(button('Not helpful')).toHaveAttribute('aria-pressed', 'true');
  await page.locator('.assistant').screenshot({ path: info.outputPath('saved-rating.png') });
  await button('Not helpful').click();
  await expect(button('Not helpful')).toHaveAttribute('aria-pressed', 'false');
  await expect(page.locator('.assistant')).toHaveCount(1);
});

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
