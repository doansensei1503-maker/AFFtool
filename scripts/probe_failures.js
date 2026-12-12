// Phase 00.1: deterministic reproduction of a FAILED API call. Force every
// /api/ response to HTTP 503 and observe whether views show an error state or
// remain stuck "Đang tải…" (and whether unhandled rejections appear).
const { chromium } = require("@playwright/test");
const BASE = process.env.BASE || "http://127.0.0.1:5000";
(async () => {
  const browser = await chromium.launch();
  const views = (process.env.VIEWS || "").split(",").filter(Boolean);
  for (const v of views) {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
    await page.route("**/api/**", (route) => route.fulfill({ status: 503,
      contentType: "application/json", body: '{"error":"simulated outage"}' }));
    await page.goto(BASE);
    await page.evaluate((name) => window.go(name), v);
    await page.waitForTimeout(500);
    const text = ((await page.textContent("#view")) || "").replace(/\s+/g, " ").trim();
    console.log(`[${v}] loading=${text.includes("Đang tải…")} empty=${text.length === 0} len=${text.length} errors=${errors.length}`);
    errors.slice(0, 2).forEach((e) => console.log("    " + e.slice(0, 160)));
    await page.close();
  }
  await browser.close();
})();
