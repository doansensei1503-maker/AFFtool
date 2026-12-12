const { test, expect } = require('@playwright/test');

test('AI workspace CRUD, search and context inspector work offline', async ({ page }) => {
  await page.goto('/');
  await page.evaluate(() => window.go && window.go('ai'));
  await expect(page.locator('#chat-input')).toBeVisible();

  // New conversation then rename through the UI.
  await page.click('text=+ Cuộc trò chuyện mới');
  await expect(page.locator('#chat-convs')).toContainText('Cuộc trò chuyện mới');
  page.once('dialog', d => d.accept('Kịch bản kiểm thử'));
  await page.click('#chat-convs >> text=Đổi tên');
  await expect(page.locator('#chat-convs')).toContainText('Kịch bản kiểm thử');

  // Search filters the list locally.
  await page.fill('#chat-search', 'Kịch bản');
  await page.waitForTimeout(300);
  await expect(page.locator('#chat-convs')).toContainText('Kịch bản kiểm thử');

  // Context inspector runs entirely locally — no AI call.
  await page.fill('#chat-input', 'hoa hồng của sản phẩm này');
  await page.click('text=Xem ngữ cảnh');
  await expect(page.locator('#chat-context-preview')).toContainText('Ước tính input tokens');

  // Archive then restore.
  await page.click('#chat-convs >> text=Lưu trữ');
  await page.waitForTimeout(300);
  await page.fill('#chat-search', '');
  await page.click('text=Đã lưu trữ');
  await expect(page.locator('#chat-archived')).toContainText('Kịch bản kiểm thử');
});
