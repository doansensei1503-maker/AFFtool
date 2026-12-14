const { test, expect } = require("@playwright/test");

async function addConnection(page, name, provider, url, key) {
  await page.locator("#conn-add-toggle").click();
  await page.locator("#conn-add-name").fill(name);
  await page.locator("#conn-add-provider").selectOption(provider);
  await page.locator("#conn-add-url").fill(url);
  await page.locator("#conn-add-key").fill(key);
  await page.locator("#conn-add-form button[type='submit']").click();
  await page.waitForTimeout(500);
}

test("Connection Manager shows independent saved connections and Add Connection form", async ({ page }) => {
  await page.goto("/#ai");
  await page.waitForSelector("#chat-input");
  await page.evaluate(() => openConnectionManager());
  await expect(page.locator(".conn-drawer")).toBeVisible();
  await addConnection(page, "KV test A", "openai_chat", "https://api.openai.com/v1", "sk-test-aaaaaaaa");
  await addConnection(page, "KV test B", "anthropic_messages", "https://api.anthropic.com", "sk-test-bbbbbbbb");
  const cards = await page.locator(".conn-card").count();
  expect(cards).toBeGreaterThanOrEqual(2);
  await expect(page.locator(".conn-card", { hasText: "KV test A" })).toBeVisible();
  await expect(page.locator(".conn-card", { hasText: "KV test B" })).toBeVisible();
  await expect(page.locator("#conn-advanced")).toBeAttached();
  // Raw diagnostics are collapsed, not shown as the primary experience.
  expect(await page.locator("#conn-diagnostics").evaluate(el => el.closest("details").open)).toBe(false);
});

test("Add Connection form can be toggled", async ({ page }) => {
  await page.goto("/#ai");
  await page.waitForSelector("#chat-input");
  await page.evaluate(() => openConnectionManager());
  await expect(page.locator("#conn-add-form")).toBeHidden();
  await page.locator("#conn-add-toggle").click();
  await expect(page.locator("#conn-add-form")).toBeVisible();
});
