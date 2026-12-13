const { test, expect } = require('@playwright/test');

function mockChat(calls) {
  return async route => {
    calls.push(route.request().postDataJSON());
    await new Promise(r => setTimeout(r, 200));
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({
      ok: true, text: 'Một kết quả duy nhất', model: 'offline-mock', input_tokens: 10,
      output_tokens: 4, latency_ms: 200, max_tokens: 500, mode: 'ECO',
      task_id: 'task-efficiency', request_id: 'req-efficiency',
      state: 'COMPLETED' }) });
  };
}

test('efficiency: no implicit AI calls when opening workspaces, chat panel or settings', async ({ page }) => {
  const calls = [];
  await page.route('**/api/ai/chat', async route => { calls.push(route.request().postDataJSON()); await route.continue(); });
  await page.route('**/api/ai/test', async route => { calls.push({ test: true }); await route.fulfill({ json: { ok: true } }); });
  await page.goto('/');
  for (const v of ['research', 'catalog', 'content', 'performance', 'overview']) {
    await page.evaluate(x => window.go(x, true), v);
    await page.waitForTimeout(300);
  }
  // Research renders the honest local aggregation report without any AI call.
  await page.evaluate(() => window.go('research', true));
  await expect(page.locator('#research-local-report')).toBeVisible({ timeout: 10000 });
  await expect(page.locator('#research-local-report')).toContainText('PARTIAL');
  await page.click('#ai-companion-open');
  await expect(page.locator('#comp-input')).toBeVisible();
  await page.click('text=Mở toàn màn hình');
  await expect(page.locator('#chat-input')).toBeVisible();
  await page.evaluate(() => window.go('settings', true));
  await page.waitForTimeout(500);
  expect(calls).toEqual([]);
});

test('efficiency: one click, one task, one final response; Enter is locked while busy', async ({ page }) => {
  const calls = [];
  const seenTaskIds = new Set();
  await page.route('**/api/ai/chat', mockChat(calls));
  page.on('response', async res => {
    if (res.url().includes('/api/ai/chat')) {
      const body = await res.json().catch(() => ({}));
      if (body.task_id) seenTaskIds.add(body.task_id);
    }
  });
  await page.goto('/#ai');
  await page.waitForSelector('#chat-input');
  await page.fill('#chat-input', 'Phân tích sản phẩm này?');
  await page.click('#chat-send');
  await expect(page.locator('#chat-send')).toBeDisabled();
  await page.keyboard.press('Enter');
  await page.click('#chat-send');
  await expect(page.locator('#chat-msgs .chat-msg.user')).toHaveCount(1);
  await expect(page.locator('#chat-meta')).toContainText('COMPLETED', { timeout: 10000 });
  // Exactly ONE answer is rendered for one request (no duplicate bubble from a
  // second DB re-render).
  await expect(page.locator('#chat-msgs .chat-msg.assistant')).toHaveCount(1);
  // Main area hides model/token/timing details; they live in the advanced details.
  await expect(page.locator('#chat-meta')).not.toContainText('tokens');
  await page.click('#chat-detail-toggle');
  await expect(page.locator('#chat-detail')).toContainText('tokens');
  // One final response: exactly one mocked completion and one completed state;
  // the offline mock has no conversation_id, so no DB row is persisted by design.
  expect(calls).toHaveLength(1);
  expect(calls[0].task_id).toBeTruthy();
  expect(seenTaskIds.size).toBeLessThanOrEqual(1);
});

test('efficiency: local arithmetic uses rule engine and sends no provider text', async ({ page }) => {
  let body = null;
  page.on('response', async res => {
    if (res.url().includes('/api/ai/chat')) body = await res.json().catch(() => null);
  });
  await page.goto('/#ai');
  await page.waitForSelector('#chat-input');
  await page.fill('#chat-input', '/calc 12 * 5');
  await page.click('#chat-send');
  await expect(page.locator('#chat-meta')).toContainText('COMPLETED', { timeout: 10000 });
  expect(body).not.toBeNull();
  expect(body.local_only).toBe(true);
  expect(body.provider).toBe('local');
});

test('efficiency: stop sends the real Task ID to backend cancel', async ({ page }) => {
  const sent = [];
  const cancels = [];
  await page.route('**/api/ai/chat', async route => {
    sent.push(route.request().postDataJSON());
    await new Promise(r => setTimeout(r, 4000));
    await route.abort('failed');
  });
  page.on('request', req => {
    if (/\/api\/ai\/tasks\/[^/]+\/cancel$/.test(req.url())) cancels.push(req.url());
  });
  await page.goto('/#ai');
  await page.waitForSelector('#chat-input');
  await page.fill('#chat-input', 'Câu hỏi cần dừng?');
  await page.click('#chat-send');
  await expect.poll(() => sent.length, { timeout: 5000 }).toBe(1);
  await expect(page.locator('#chat-stop')).toBeEnabled();
  await page.click('#chat-stop');
  await page.waitForTimeout(600);
  expect(cancels).toHaveLength(1);
  expect(cancels[0]).toContain(sent[0].task_id);
  // The chat request itself is mocked here, so the backend has no task row to
  // cancel. Honest UI outcome is an unconfirmed CANCELLING state, not a fake
  // gateway-stopped claim. Backend cancel semantics are covered by P0 tests.
  await expect(page.locator('#chat-meta')).toContainText('CANCELLING');
});

