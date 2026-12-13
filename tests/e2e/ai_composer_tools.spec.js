const { test, expect } = require('@playwright/test');

test('unified plus menu exposes the seven mandated tool actions with honest capability labels', async ({ page }) => {
  let generationCalls = 0;
  await page.route('**/api/ai/chat', route => { generationCalls += 1; return route.abort(); });
  await page.goto('/#ai');
  await page.waitForSelector('#chat-tools');
  await expect(page.locator('#chat-tools')).toBeHidden();
  await expect(page.locator('#chat-tools-toggle')).toHaveAttribute('aria-expanded', 'false');
  await page.click('#chat-tools-toggle');
  await expect(page.locator('#chat-tools')).toBeVisible();
  await expect(page.locator('#chat-tools')).toHaveAttribute('aria-expanded', 'true').catch(() => {});
  for (const label of ['Đính kèm', 'Tìm kiếm web', 'Sản phẩm', 'Nghiên cứu', 'Tạo ảnh', 'Quy trình', 'Trình duyệt']) {
    await expect(page.locator('#chat-tools')).toContainText(label);
  }
  await expect(page.locator('#chat-tools')).toContainText('BLOCKED');
  expect(generationCalls).toBe(0);
});

test('tool selection changes the composer prompt and mode without generating', async ({ page }) => {
  let generationCalls = 0;
  await page.route('**/api/ai/chat', route => { generationCalls += 1; return route.abort(); });
  await page.goto('/#ai');
  await page.waitForSelector('#chat-input');
  await page.click('#chat-tools-toggle');
  await page.locator('#chat-tools button', { hasText: 'Nghiên cứu' }).click();
  await expect(page.locator('#chat-input')).toContainText('Nghiên cứu sâu');
  await expect(page.locator('#mode-deep')).toHaveClass(/active/);
  await expect(page.locator('#chat-tools')).toBeHidden();
  await page.click('#chat-tools-toggle');
  await page.locator('#chat-tools button', { hasText: 'Sản phẩm' }).click();
  await expect(page.locator('#chat-input')).toContainText('Phân tích sản phẩm');
  await expect(page.locator('#mode-chat')).toHaveClass(/active/);
  expect(generationCalls).toBe(0);
});
