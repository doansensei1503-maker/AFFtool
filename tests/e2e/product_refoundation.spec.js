const { test, expect } = require('@playwright/test');

test('product refoundation: 5 business areas + global utilities, no legacy menu', async ({ page }) => {
  await page.goto('/');
  const labels = await page.locator('#nav button').allTextContents();
  expect(labels).toHaveLength(9);
  expect(labels.join(' ')).toContain('Tổng quan');
  expect(labels.join(' ')).toContain('Nghiên cứu');
  expect(labels.join(' ')).toContain('Sản phẩm');
  expect(labels.join(' ')).toContain('Nội dung');
  expect(labels.join(' ')).toContain('Hiệu suất');
  expect(labels.join(' ')).toContain('AFFtool AI');
  expect(labels.join(' ')).toContain('Tác vụ');
  expect(labels.join(' ')).toContain('Cài đặt');
  for (const legacy of ['Product Hunter', 'Command Center', 'Work Log', 'AI Assistant', 'Watchlist', 'Profit Calculator']) {
    expect(labels.join(' ')).not.toContain(legacy);
  }
  expect(await page.title()).toBe('AFFtool · Affiliate Intelligence');
});

test('opening any workspace or AI panel makes zero generation calls', async ({ page }) => {
  let calls = 0;
  await page.route('**/api/ai/chat', async route => { calls++; await route.continue(); });
  await page.goto('/');
  for (const v of ['research', 'catalog', 'content', 'performance', 'overview']) {
    await page.evaluate(x => window.go(x, true), v);
    await expect.poll(() => page.evaluate(() => window.routeState()), { timeout: 8000 })
      .toMatchObject({ name: v, state: 'READY' });
  }
  await page.click('#ai-companion-open');
  await expect(page.locator('#ai-companion')).toBeVisible();
  expect(calls).toBe(0);
  await page.click('text=Mở toàn màn hình');
  await expect(page.locator('#chat-input')).toBeVisible();
  expect(calls).toBe(0);
});

test('context is inferred from the active workspace and product', async ({ page }) => {
  await page.goto('/');
  await page.evaluate(() => window.go('catalog', true));
  await page.waitForTimeout(400);
  await page.click('#ai-companion-open');
  await expect(page.locator('#comp-context')).toContainText('Sản phẩm');
  const pid = await page.evaluate(() => {
    const p = document.querySelector('.cmp-pick');
    return p ? Number(p.value) : null;
  });
  if (pid) {
    await page.evaluate(id => window.focusProduct(id), pid);
    await page.waitForTimeout(400);
    await page.evaluate(() => window.go('ai', true));
    await page.waitForTimeout(400);
    await expect(page.locator('#chat-context-chips')).toContainText('Sản phẩm');
  }
});

test('one question creates exactly one outbound chat request even on rapid clicks', async ({ page }) => {
  let calls = 0;
  await page.route('**/api/ai/chat', async route => {
    calls++;
    await new Promise(r => setTimeout(r, 250));
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({
      ok: true, text: 'Một câu trả lời', model: 'mock', input_tokens: 10,
      output_tokens: 3, latency_ms: 250, max_tokens: 800, mode: 'ECO',
      task_id: 'task-e2e', request_id: 'req-e2e' }) });
  });
  await page.goto('/#ai');
  await page.waitForSelector('#chat-input');
  await page.fill('#chat-input', 'Hoa hồng sản phẩm này?');
  await page.click('#chat-send');
  await page.click('#chat-send');
  await page.keyboard.press('Enter');
  await expect(page.locator('#chat-meta')).toContainText('COMPLETED', { timeout: 10000 });
  expect(calls).toBe(1);
  await expect(page.locator('#ai-result-body')).toContainText('Một câu trả lời');
});
