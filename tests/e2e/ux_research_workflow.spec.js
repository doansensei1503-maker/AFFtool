const { test, expect } = require("@playwright/test");

test("Start Research runs an inline task and keeps the user in Research", async ({ page }) => {
  await page.goto("/#research");
  await page.waitForSelector("#research-run");
  await page.locator("#research-input").fill("nồi chiên dưới 500k");
  await page.locator("#research-run").click();
  // Deterministic local workflow; no AI request and no redirect to chat.
  await page.waitForFunction(() => {
    const b = document.querySelector("#research-results");
    return b && b.textContent.trim().length > 20 && !/Đang chạy/.test(b.textContent);
  }, null, { timeout: 15000 });
  const state = await page.evaluate(() => ({
    hash: location.hash,
    text: document.querySelector("#research-results").textContent,
    hasHandoff: !!window._aiResearchHandoff?.research_id,
    modal: !!document.querySelector("#saved-result-modal"),
  }));
  expect(state.hash).toBe("#research");
  expect(state.hasHandoff).toBe(true);
  expect(/BLOCKED|PARTIAL|bước local|Không có dữ liệu|Mục tiêu/.test(state.text)).toBe(true);
});

test("Research report offers direct Studio and Product handoff actions", async ({ page }) => {
  await page.goto("/#research");
  await page.waitForSelector("#research-run");
  await page.locator("#research-input").fill("so sánh sản phẩm đã lưu");
  await page.locator("#research-run").click();
  await page.waitForFunction(() => {
    const b = document.querySelector("#research-results");
    return b && /Mở báo cáo đầy đủ|Không có dữ liệu/.test(b.textContent);
  }, null, { timeout: 15000 });
  await expect(page.locator("#research-results")).toContainText("Chuyển sang Studio");
});
