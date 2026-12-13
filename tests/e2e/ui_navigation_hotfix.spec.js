const { test, expect } = require('@playwright/test');

test('AI exit, companion close and picker work with zero generation', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  let calls = 0;
  await page.route('**/api/ai/chat', async route => { calls++; await route.abort(); });
  await page.goto('/#research');
  await expect(page.locator('#research-input')).toBeVisible();
  await page.click('#ai-companion-open');
  await expect(page.locator('#ai-companion')).toBeVisible();
  await page.click('#comp-close');
  await expect(page.locator('#ai-companion')).toBeHidden();
  await page.click('#ai-companion-open');
  await page.keyboard.press('Escape');
  await expect(page.locator('#ai-companion')).toBeHidden();
  await page.click('#ai-companion-open');
  await page.getByRole('button', { name: 'Mở toàn màn hình' }).click();
  await expect(page.locator('#chat-input')).toBeVisible();
  await expect(page.locator('#ai-companion')).toBeHidden();
  await expect(page.locator('#chat-context-picker')).toBeHidden();
  await page.getByRole('button', { name: '+ Thêm ngữ cảnh' }).click();
  await expect(page.locator('#chat-context-picker')).toBeVisible();
  await page.locator('#chat-context-picker input[value="customer"]').check();
  await expect(page.locator('.chat-ctx[value="customer"]')).toBeChecked();
  await page.locator('#chat-context-picker input[value="customer"]').uncheck();
  await expect(page.locator('.chat-ctx[value="customer"]')).toHaveCount(0);
  await page.evaluate(() => window.go('research', true));
  await expect(page.locator('#research-input')).toBeVisible();
  await expect(page.locator('.sidebar')).toBeVisible();
  await expect(page).toHaveURL(/#research$/);
  expect(calls).toBe(0);
});

test('direct AI launch returns to overview; no unsolicited financial context', async ({ page }) => {
  await page.goto('/#ai');
  await expect(page.locator('#chat-input')).toBeVisible();
  await expect(page.locator('.chat-ctx[value="finance"]')).toHaveCount(0);
  await expect(page.locator('#chat-context-picker')).toBeHidden();
  // Prototype AI layout: conversation sidebar, centered greeting, mode switch.
  await expect(page.locator('.ai-side')).toBeVisible();
  await expect(page.locator('.ai-empty h2')).toContainText('Hôm nay bạn muốn làm gì');
  await expect(page.locator('#mode-chat')).toHaveClass(/active/);
  await page.evaluate(() => window.go('overview', true));
  await expect(page).toHaveURL(/#overview$/);
  await expect(page.locator('.sidebar')).toBeVisible();
  await page.click('#nav button[data-v="performance"]');
  await expect.poll(() => page.evaluate(() => window.routeState())).toMatchObject({name:'performance',state:'READY'});
  await page.click('#nav button[data-v="ai"]');
  await expect(page.locator('#chat-input')).toBeVisible();
  await expect(page.locator('.chat-ctx[value="finance"]')).toHaveCount(0);
  await expect(page.locator('.chat-ctx[value="performance"]')).toHaveCount(0);
  await page.click('#ai-result-toggle');
  await expect(page.locator('#ai-result-panel')).toBeVisible();
  await page.click('#result-fullscreen');
  await expect(page.locator('.ai-main')).toBeHidden();
  await page.click('#result-fullscreen');
  await expect(page.locator('.ai-main')).toBeVisible();
  await page.evaluate(() => window.go('performance'));
  await page.evaluate(() => window.go('performance', true));
  await expect(page).toHaveURL(/#performance$/);
});



