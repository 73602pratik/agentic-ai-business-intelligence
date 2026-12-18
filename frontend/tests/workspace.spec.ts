import { expect, test } from '@playwright/test';

test('demo chart, SQL, table, CSV, chat bookmarks and a contextual question', async ({
  page,
}, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto('/');
  await expect(page.locator('.plot svg.recharts-surface')).toBeVisible({ timeout: 15000 });
  await page.screenshot({ path: testInfo.outputPath('workspace.png') });
  const btn = (name: string) => page.getByRole('button', { name, exact: true });
  await btn('Table').click();
  await expect(page.getByRole('cell', { name: '£1,461,756.25' })).toBeVisible();
  await btn('SQL').click();
  await expect(page.locator('pre.sql')).toContainText('SELECT');
  const csv = page.waitForEvent('download');
  await btn('Download CSV').click();
  expect((await csv).suggestedFilename()).toMatch(/net_revenue.*csv/);
  await btn('Chart').click();
  await page.getByLabel('Chart type').selectOption('bar');
  await expect(page.locator('.recharts-bar')).toBeVisible();
  await btn('Expand result').click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await btn('Save chat').click();
  await btn('Saved chats').click();
  await page.getByRole('dialog').getByText('Monthly revenue trends').click();
  await btn('Break it down by country').click();
  await expect(page.locator('.assistant')).toHaveCount(2);
  await expect(page.locator('.assistant').last()).toContainText('United Kingdom');
  await page.reload();
  await expect(page.locator('.assistant')).toHaveCount(2);
  await btn('New chat').click();
  await page.getByLabel('Ask a question').fill('Forecast net revenue for the next three months.');
  await btn('Send question').click();
  await expect(page.locator('.forecast-info')).toContainText('Model evaluation');
  await btn('Metric explorer').click();
  await expect(page.getByRole('dialog')).toContainText('£9,020,933.03');
  await btn('Ask in chat').click();
  await expect(page.locator('.assistant')).toHaveCount(2);
  await page.keyboard.press('Control+k');
  await page.getByLabel('Search chat titles').fill('average order');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Average order value', exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});

test('mobile layout keeps chat, navigation and results reachable', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.locator('.plot svg.recharts-surface')).toBeVisible({ timeout: 15000 });
  await page.screenshot({ path: testInfo.outputPath('mobile.png') });
  await expect(page.getByRole('complementary')).toBeHidden();
  await page.getByLabel('Toggle sidebar').click();
  await page.getByRole('button', { name: 'New chat' }).click();
  await expect(page.getByRole('complementary')).toBeHidden();
  await page.getByLabel('Ask a question').fill('Show net profit in 2011');
  await page.getByLabel('Ask a question').press('Enter');
  await expect(page.getByText('Outside the available data')).toBeVisible();
  await expect(page.getByLabel('Ask a question')).toBeInViewport();
});
