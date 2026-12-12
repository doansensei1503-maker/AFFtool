// Phase 00.1: reproduce the race that leaves the view stuck on "Đang tải…":
// navigate between views FASTER than the API responses (the user clicks the
// nav quickly, or the 30s auto-refresh overlaps a navigation).
const { chromium } = require("@playwright/test");
const BASE = process.env.BASE || "http://127.0.0.1:5000";
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  await page.goto(BASE);
  await page.evaluate(() => {
    // Simulate slow backend (a 1.5s delay on top of each response).
    const orig = window.fetch;
    window.fetch = (...a) => new Promise((res, rej) =>
      setTimeout(() => orig(...a).then(res, rej), 1500));
  });
  for (const v of ["operator", "dashboard", "products", "operations", "settings", "actions"]) {
    await page.evaluate((name) => window.go(name), v);
    await page.waitForTimeout(120);  // click faster than the render
  }
  await page.waitForTimeout(6000);
  const text = ((await page.textContent("#view")) || "").replace(/\s+/g, " ").trim();
  console.log("final view:", await page.evaluate(() => window.current || location.hash));
  console.log("loading:", text.includes("Đang tải…"), "len:", text.length, "text:", text.slice(0, 180));
  console.log("errors:", errors);
  await browser.close();
})();
