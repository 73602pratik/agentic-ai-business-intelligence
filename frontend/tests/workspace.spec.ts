import { expect, test } from '@playwright/test';
import { readFile } from 'node:fs/promises';

test('public campus dashboard links history, projections, questions and CSV on mobile', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByRole('link', { name: 'University analytics' }).click();
  await expect(page.getByRole('heading', { name: 'Student enrollment' })).toBeVisible();
  await page.getByTitle('Change university').click();
  await page.getByRole('searchbox').fill('Berkeley');
  await page.getByRole('button', { name: /University of California-Berkeley/ }).click();
  await page.getByRole('button', { name: /Faculty.*1,954/ }).click();
  await expect(page.getByRole('heading', { name: 'Faculty forecast' })).toBeVisible();
  await page.getByRole('button', { name: 'Table', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Annual trend' })).toContainText('2,120');
  const file = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export CSV' }).click();
  const csv = await readFile(await (await file).path(), 'utf8');
  expect(csv).toContain('110635,2023,Reported,45699,1954,9658,46036,1859,9029');
  expect(csv).toContain('110635,2028,Forecast,47129,2120,10828,,,');

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Chart', exact: true }).click();
  await expect(page.locator('.recharts-surface').first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole('button', { name: 'Ask Meridian' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: 'Forecast faculty in 2027' }).click();
  await expect(dialog).toContainText('2,089 in 2027 (forecast)');
  const question = dialog.getByRole('textbox');
  await question.fill('What about staff?');
  await question.press('Enter');
  await expect(dialog).toContainText('10,588 in 2027 (forecast)');
  await question.fill('Show staff salaries in 2023');
  await question.press('Enter');
  await expect(dialog).toContainText('Ask about students, faculty or staff');
  await dialog.getByRole('button', { name: 'Close' }).click();
  await expect(page.getByRole('heading', { name: 'Staff forecast' })).toBeVisible();
  await page.goto('/university');
  await expect(page.getByRole('heading', { name: 'Student enrollment' })).toBeVisible();
});

test('demo answer feedback survives a reload and can be changed or cleared', async ({ page }, info) => {
  await page.goto('/');
  const helpful = page.getByRole('button', { name: 'Helpful', exact: true });
  const unhelpful = page.getByRole('button', { name: 'Not helpful', exact: true });
  await helpful.click();
  await expect(helpful).toHaveAttribute('aria-pressed', 'true');
  await page.reload();
  await expect(helpful).toHaveAttribute('aria-pressed', 'true');
  await page.setViewportSize({ width: 390, height: 844 });
  await unhelpful.click();
  await expect(helpful).toHaveAttribute('aria-pressed', 'false');
  await expect(unhelpful).toHaveAttribute('aria-pressed', 'true');
  await expect(unhelpful).toBeInViewport();
  await page.screenshot({ path: info.outputPath('feedback-mobile.png') });
  await unhelpful.click();
  await expect(unhelpful).toHaveAttribute('aria-pressed', 'false');
  await page.reload();
  await expect(unhelpful).toHaveAttribute('aria-pressed', 'false');
});

test('interrupted chat checks history before retrying and finds a late answer', async ({ page }) => {
  const question = 'Show net revenue in 2011.';
  const id = 'ac451149-f925-4776-9925-af8ce4023287';
  const answerId = 'dc38a882-ae1c-43d9-8d7b-d797ff30ef3d';
  const now = new Date().toISOString();
  const chat = { id, title: question, created_at: now, updated_at: now };
  const pair = [
    { id: 'question', role: 'user', content: question, created_at: now },
    {
      id: answerId,
      role: 'assistant',
      content: 'Saved answer',
      created_at: now,
      response_payload: { message_id: answerId, question, client_request_id: '' },
    },
  ];
  let attempts = 0;
  let saved = false;
  await page.route('**/api/session', (route) =>
    route.fulfill({ json: { configured: true, user: 'user_a' } }),
  );
  await page.route('**/api/v1/conversations?limit=100', (route) =>
    route.fulfill({ json: { conversations: [] } }),
  );
  await page.route('**/api/v1/conversations', (route) => route.fulfill({ status: 201, json: chat }));
  await page.route('**/messages?limit=100', (route) =>
    route.fulfill({ json: { messages: saved ? pair : [] } }),
  );
  await page.route('**/api/v1/chat/stream', (route) => {
    attempts++;
    const requestId = route.request().postDataJSON().client_request_id;
    expect(requestId).toMatch(/^[0-9a-f-]{36}$/);
    pair[1].response_payload!.client_request_id = requestId;
    return route.fulfill({
      contentType: 'text/event-stream',
      body: 'event: progress\ndata: {"stage":"querying"}\n\n',
    });
  });
  await page.goto('/');
  await page.getByLabel('Ask a question').fill(question);
  await page.getByRole('button', { name: 'Send question' }).click();
  await expect(page.getByRole('alert').filter({ hasText: /interrupted/i })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Edit question' })).toBeVisible();
  saved = true;
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByText('Saved answer', { exact: true })).toBeVisible();
  await expect(page.locator('.question')).toHaveCount(1);
  expect(attempts).toBe(1);
});

test('stop preserves a draft and retry sends the original request ID', async ({ page }) => {
  const question = 'Show repeat customers in 2011.';
  const id = 'ac451149-f925-4776-9925-af8ce4023287';
  const now = new Date().toISOString();
  const chat = { id, title: question, created_at: now, updated_at: now };
  const requests: string[] = [];
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const draft = page.getByLabel('Ask a question');
  await page.route('**/api/session', (route) =>
    route.fulfill({ json: { configured: true, user: 'user_a' } }),
  );
  await page.route('**/api/v1/conversations?limit=100', (route) =>
    route.fulfill({ json: { conversations: [chat] } }),
  );
  await page.route('**/messages?limit=100', (route) => route.fulfill({ json: { messages: [] } }));
  await page.route('**/api/v1/chat/stream', (route) => {
    const body = route.request().postDataJSON();
    requests.push(body.client_request_id);
    if (requests.length === 1) return; // Keep the first request open until the user stops it.
    const result = {
      ...body,
      message_id: 'dc38a882-ae1c-43d9-8d7b-d797ff30ef3d',
      status: 'success',
      answer: 'Recovered reply',
      selected_agent: 'customer',
      routing_reason: 'Customer question',
    };
    return route.fulfill({
      contentType: 'text/event-stream',
      body: 'event: result\ndata: ' + JSON.stringify(result) + '\n\n',
    });
  });
  await page.goto('/');
  await page.getByTitle(question, { exact: true }).first().click();
  await draft.fill(question);
  await button('Send question').click();
  await expect.poll(() => requests.length).toBe(1);
  await draft.fill('What about 2010?');
  await button('Stop waiting').click();
  await button('Try again').click();
  await expect(page.getByText('Recovered reply', { exact: true })).toBeVisible();
  expect(requests[0]).toMatch(/^[0-9a-f-]{36}$/);
  expect(requests).toEqual([requests[0], requests[0]]);
  await expect(draft).toHaveValue('What about 2010?');
  await expect(page.locator('.question')).toHaveCount(1);
});

test('chart survives dialog and tab changes without exposing hidden controls', async ({ page }) => {
  await page.goto('/');
  const plot = page.locator('.plot svg.recharts-surface').first();
  await expect(plot).toBeVisible();
  const original = await plot.elementHandle();
  const click = (name: string) => page.getByRole('button', { name, exact: true }).click();
  await click('Sign in to live workspace');
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await click('Table');
  await expect(plot).toBeHidden();
  await expect(page.getByRole('combobox', { name: 'Chart type' })).toHaveCount(0);
  await click('SQL');
  await page.setViewportSize({ width: 390, height: 844 });
  await click('Chart');
  await expect(plot).toBeVisible();
  expect(await original.evaluate((svg) => svg.isConnected)).toBe(true);
  await expect.poll(() => plot.evaluate((svg) => svg.clientWidth)).toBeLessThan(390);
});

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

test('customer segments, retention follow-up and customer metrics stay consistent', async ({
  page,
}, testInfo) => {
  await page.goto('/');
  await expect(page.locator('.plot svg.recharts-surface')).toBeVisible({ timeout: 15000 });
  await page.getByRole('button', { name: 'New chat' }).click();
  await page
    .getByRole('main')
    .getByRole('button', { name: /Customer segments/ })
    .click();
  const chart = page.locator('dl[aria-label="Customers by RFM segment"]');
  for (const segment of ['High value', 'Inactive', 'One-time', 'Repeat'])
    await expect(chart.getByText(segment, { exact: true })).toBeVisible();
  await expect(chart.getByText(/^\d+(?:\.\d+)?%$/)).toHaveCount(4);
  await page.screenshot({ path: testInfo.outputPath('customers.png') });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(chart).toBeVisible();
  expect(await chart.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath('customers-mobile.png') });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole('button', { name: 'Table', exact: true }).click();
  await expect(page.getByRole('columnheader', { name: 'RFM segment' })).toBeVisible();
  await page.getByRole('button', { name: 'Retention · Jan–Nov 2011' }).click();
  await expect(page.locator('.assistant').last().locator('.result-card')).toContainText(/\d+\.\d+%/);

  await page.getByRole('button', { name: 'Metric explorer' }).click();
  const explorer = page.getByRole('dialog');
  const metric = explorer.getByRole('combobox', { name: 'Metric' });
  await metric.selectOption('purchase_frequency');
  await expect(explorer).toContainText(/\d+\.\d+ orders per customer/);
  await metric.selectOption('customer_recency');
  await expect(explorer).toContainText(/\d+\.\d+ days/);
  await metric.selectOption('customer_retention_rate');
  await expect(explorer).toContainText('buyers in the prior period');
  await explorer.getByRole('combobox', { name: 'Year' }).selectOption('2010');
  await expect(explorer).toContainText('No data');
});
