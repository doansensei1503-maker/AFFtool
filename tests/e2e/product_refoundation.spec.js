const { test, expect } = require('@playwright/test');

test('product refoundation: 5 business areas + global utilities, no legacy menu', async ({ page }) => {
  await page.goto('/');
  const labels = await page.locator('#nav button').allTextContents();
  // The search utility button is appended to the nav container; the 9 primary
  // destinations must all be present.
  expect(labels.length).toBeGreaterThanOrEqual(9);
  expect(labels.join(' ')).toContain('Tổng quan');
  expect(labels.join(' ')).toContain('Nghiên cứu');
  expect(labels.join(' ')).toContain('Sản phẩm');
  expect(labels.join(' ')).toContain('Nội dung');
  expect(labels.join(' ')).toContain('Hiệu suất');
  expect(labels.join(' ')).toContain('AFFtool AI');
  expect(labels.join(' ')).toContain('Chiến dịch & tác vụ');
  expect(labels.join(' ')).toContain('Cài đặt');
  for (const legacy of ['Product Hunter', 'Command Center', 'Work Log', 'AI Assistant', 'Watchlist', 'Profit Calculator']) {
    expect(labels.join(' ')).not.toContain(legacy);
  }
  expect(await page.title()).toBe('AFFtool · Affiliate Intelligence');
  // Design 2.0: SVG icon system (no emoji primary icons) and the teal accent.
  expect(await page.locator('#nav button[data-v="overview"] svg').count()).toBe(1);
  const accent = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--accent').trim());
  expect(accent.toLowerCase()).toBe('#2563eb');
  // Sidebar is 220px expanded and 64px collapsed.
  expect(Math.round(await page.locator('.sidebar').evaluate(el => el.getBoundingClientRect().width))).toBe(220);
  await page.click('#nav-toggle');
  expect(Math.round(await page.locator('.sidebar').evaluate(el => el.getBoundingClientRect().width))).toBe(64);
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
  // Full-screen: the business sidebar is hidden, only chat + conversation sidebar remain.
  await expect(page.locator('#shell')).toHaveClass(/ai-focus/);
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
    // Easy chip removal: unchecking the product chip drops it from the context.
    await page.locator('#chat-context-chips input.chat-ctx[value="product"]').click();
    await expect(page.locator('#chat-context-chips input.chat-ctx[value="product"]')).toHaveCount(0);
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

test('business journey: one goal → local workflow → full report → real draft, zero AI calls', async ({ page }) => {
  let chatCalls = 0;
  await page.route('**/api/ai/chat', route => {
    chatCalls += 1;
    route.fulfill({ status: 500, contentType: 'application/json', body: '{}' });
  });
  const name = 'E2E workflow product ' + Date.now();
  const created = await page.request.post('/api/products', { data: {
    name, platform: 'shopee', price: 990000, commission_rate: 12,
    sales_volume: 1200, review_count: 240, rating: 4.6,
    content_opportunity: 0.8, seller_trust: 0.9, data_status: 'real' } });
  expect(created.ok()).toBeTruthy();
  const pid = (await created.json()).id;
  try {
    await page.goto('/#research');
    await page.waitForSelector('#research-input');
    await page.fill('#research-input', 'Tìm sản phẩm tiềm năng từ dữ liệu đã lưu');
    await page.click('#research-run');
    await expect(page.locator('#research-results')).toContainText('Mở báo cáo đầy đủ', { timeout: 15000 });
    await expect(page.locator('#research-results')).toContainText('không generation call');
    await page.click('#research-results >> text=Mở báo cáo đầy đủ');
    await expect(page.locator('#saved-result-body')).toContainText(name);
    await expect(page.locator('#saved-result-body')).toContainText('Nhu cầu 25%');
    await expect(page.locator('#saved-result-body')).toContainText('Thiếu: market API');
    await page.click('#saved-result-modal >> text=Lưu vào nội dung');
    await expect(page.locator('#st-versions')).toContainText(name, { timeout: 10000 });
    expect(chatCalls).toBe(0);
  } finally {
    await page.request.delete('/api/products/' + pid);
  }
});


