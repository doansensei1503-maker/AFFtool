// Directive 018 Gate A regression: the business user's real symptom —
// every page must load, AND must recover from backend failure instead of
// showing infinite "Đang tải…".
const { test, expect, chromium } = require("@playwright/test");

const BASE = process.env.BASE || "http://127.0.0.1:5000";
const VIEWS = ["actions", "operator", "hunter", "dashboard", "products", "operations",
               "studio", "worklog", "performance", "calendar", "viral", "reviews",
               "compare", "watchlist", "profit", "ai", "settings"];

test.describe("Gate A — router recovery", () => {
  test("all 17 views render real content (no stuck loading)", async ({ browser }) => {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    for (const v of VIEWS) {
      await page.goto(`${BASE}/#${v}`);
      await page.reload({ waitUntil: "networkidle" });
      const text = (await page.textContent("#view")) || "";
      expect(text, `view ${v}`).not.toContain("Đang tải…");
      expect(text.trim().length, `view ${v}`).toBeGreaterThan(50);
    }
    expect(errors).toEqual([]);
  });

  test("HTTP 503 on every API -> ERROR state with retry, never infinite loading", async ({ browser }) => {
    for (const v of VIEWS) {
      const page = await browser.newPage();
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.route("**/api/**", (route) => route.fulfill({
        status: 503, contentType: "application/json", body: '{"error":"simulated outage"}',
      }));
      await page.goto(BASE);
      await page.evaluate((name) => window.go(name), v);
      await expect(page.locator("#view")).toContainText("Không tải được trang", { timeout: 5000 });
      await expect(page.locator("#view button", { hasText: "Thử lại" })).toBeVisible();
      expect(await page.evaluate(() => window.routeState().state)).toBe("ERROR");
      expect(errors).toEqual([]);
      await page.close();
    }
  });

  test("invalid JSON -> MEDIA_TYPE error, not rendered as data", async ({ browser }) => {
    const page = await browser.newPage();
    await page.route("**/api/**", (route) => route.fulfill({
      status: 200, contentType: "text/html", body: "<html>wrong</html>",
    }));
    await page.goto(BASE);
    await page.evaluate(() => window.go("dashboard"));
    await expect(page.locator("#view")).toContainText("Không tải được trang", { timeout: 5000 });
    await expect(page.locator("#view")).toContainText("MEDIA_TYPE");
  });

  test("rapid navigation -> only the newest view wins", async ({ browser }) => {
    const page = await browser.newPage();
    await page.goto(BASE);
    await page.evaluate(() => {
      const orig = window.fetch;
      window.fetch = (...a) => new Promise((r, j) => setTimeout(() => orig(...a).then(r, j), 700));
    });
    await page.evaluate(() => {
      window.go("operator");
      window.go("products");
      window.go("watchlist");
      window.go("actions");
    });
    await page.waitForTimeout(2000);
    expect(await page.evaluate(() => window.routeState().name)).toBe("actions");
    await expect(page.locator("#view")).toContainText("VIỆC HÔM NAY");
    expect(await page.evaluate(() => window.routeState().state)).toBe("READY");
  });
});
