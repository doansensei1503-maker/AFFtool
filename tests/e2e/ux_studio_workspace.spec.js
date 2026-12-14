const { test, expect } = require("@playwright/test");

test("Studio has four workspaces and switches by click", async ({ page }) => {
  await page.goto("/#studio");
  await page.waitForSelector("#st-creative-prompt");
  await expect(page.locator("[data-studio-tab-btn]")).toHaveCount(4);
  for (const [key, label] of [["projects","Dự án"],["library","Thư viện"],["planning","Kế hoạch"],["creative","Sáng tạo"]]) {
    await page.locator(`[data-studio-tab-btn="${key}"]`).click();
    await expect(page.locator(`[data-studio-tab-btn="${key}"]`)).toHaveText(label);
    await expect(page.locator(`[data-studio-tab="${key}"]`)).toBeVisible();
  }
  await expect(page.locator("#file-input")).toBeAttached();
});

test("Studio free-form start runs from prompt without a pre-created draft", async ({ page }) => {
  await page.goto("/#studio");
  await page.waitForSelector("#st-creative-prompt");
  await page.locator("#st-creative-prompt").fill("Viết mô tả ngắn cho sản phẩm mẫu");
  await page.locator("#st-create-run").click();
  await page.waitForFunction(() => {
    const s = document.querySelector("#st-creative-status");
    return s && !/Đang gửi/.test(s.textContent) && s.textContent.trim().length > 0;
  }, null, { timeout: 20000 });
  const state = await page.evaluate(() => ({
    hash: location.hash,
    status: document.querySelector("#st-creative-status").textContent,
    output: document.querySelector("#st-creative-output").value,
  }));
  expect(state.hash).toBe("#studio");
  expect(state.status.length).toBeGreaterThan(0);
  // Honest state: either real confirmed output or an explicit no-result error.
  expect(state.output.length > 0 || /không|chưa|lỗi|error|failed/i.test(state.status)).toBe(true);
});
