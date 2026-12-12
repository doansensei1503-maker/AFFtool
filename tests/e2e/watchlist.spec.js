// Directive 018 Phase 00.4: Watchlist full behavior audit in the REAL UI.
const { test, expect } = require("@playwright/test");

test.describe("Watchlist acceptance", () => {
  test("add -> persist on reload -> remove", async ({ page, baseURL }) => {
    await page.goto(`${baseURL}/#products`, { waitUntil: "networkidle" });
    const name = "E2E Watchlist " + Date.now();
    await page.fill("#f-name", name);
    await page.click("button.btn:has-text('Thêm')");
    await expect(page.locator("#view")).toContainText(name, { timeout: 5000 });

    await page.goto(`${baseURL}/#watchlist`, { waitUntil: "networkidle" });
    await page.selectOption("#wl-add", { label: name });
    await page.click("button:has-text('Thêm vào Watchlist')");
    await expect(page.locator("#view")).toContainText(name, { timeout: 5000 });

    await page.reload({ waitUntil: "networkidle" });
    await expect(page.locator("#view")).toContainText(name);  // DB persistence

    const row = page.locator("table tr", { hasText: name });
    await row.locator("button:has-text('Bỏ')").click();
    await expect(page.locator("table tr", { hasText: name })).toHaveCount(0, { timeout: 5000 });
  });

  test("backend offline -> ERROR state with retry, no infinite loading", async ({ page, baseURL }) => {
    await page.route("**/api/watchlist", (r) => r.abort());
    await page.goto(`${baseURL}/#watchlist`);
    await expect(page.locator("#view")).toContainText("Không tải được trang", { timeout: 5000 });
    await expect(page.locator("#view button", { hasText: "Thử lại" })).toBeVisible();
    expect((await page.textContent("#view")).includes("Đang tải…")).toBe(false);
  });
});
