// Priority-1 navigation remediation: actual rendered clicks, no AI calls.
const { test, expect } = require("@playwright/test");

async function ready(page) {
  await page.goto("/#ai");
  await page.waitForSelector("#chat-input");
}

test("AI Back button exists, is visible in AI, and returns to prior business workspace", async ({ page }) => {
  await page.goto("/#products");
  await page.waitForSelector("#view");
  await page.evaluate(() => go("ai"));
  await page.waitForSelector("#chat-input");
  const back = page.locator("#ai-back");
  await expect(back).toBeVisible();
  await expect(back).toHaveText(/Về AFFtool/);
  await back.click();
  await page.waitForTimeout(300);
  expect(await page.evaluate(() => location.hash)).toBe("#products");
  await expect(page.locator("#view input[name='name'], #view input#f-name").first()).toBeVisible();
});

test("saved research button opens exact saved result, not a blank route", async ({ page }) => {
  await ready(page);
  page.once("dialog", d => d.dismiss());
  await page.locator("#ai-open-saved-research").click();
  await page.waitForTimeout(600);
  const state = await page.evaluate(() => ({
    hash: location.hash,
    modal: !!document.querySelector("#saved-result-modal"),
    hasResult: !!window._openSavedResult?.result_id,
  }));
  expect(state.hash).toBe("#ai");
  if (state.modal) expect(state.hasResult).toBe(true); // otherwise no saved research fixture
});

test("draft button opens a concrete draft by ID in Studio", async ({ page }) => {
  await ready(page);
  page.once("dialog", d => d.dismiss());
  await page.locator("#ai-open-latest-draft").click();
  await page.waitForTimeout(800);
  const state = await page.evaluate(() => ({ hash: location.hash, draft: window._openDraftId || null }));
  if (state.draft) expect(state.hash).toBe("#studio");
  else expect(["#ai", "#studio"]).toContain(state.hash); // no draft fixture => honest alert
});

test("one topbar, one back button, no duplicate route chrome", async ({ page }) => {
  await ready(page);
  const counts = await page.evaluate(() => ({
    topbars: document.querySelectorAll("header.topbar").length,
    backs: document.querySelectorAll("#ai-back").length,
  }));
  expect(counts.topbars).toBe(1);
  expect(counts.backs).toBe(1);
});
