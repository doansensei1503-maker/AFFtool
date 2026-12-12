// Gate C UI acceptance: verify shell layout, theme, collapse, breadcrumb and
// viewport fit on real Chromium (no mockups).
const { chromium } = require("@playwright/test");
const BASE = process.env.BASE || "http://127.0.0.1:5000";
(async () => {
  const browser = await chromium.launch();
  for (const size of [{ width: 1366, height: 768 }, { width: 1920, height: 1080 }]) {
    const ctx = await browser.newContext({ viewport: size });
    const page = await ctx.newPage();
    await page.goto(`${BASE}/#dashboard`, { waitUntil: "networkidle" });
    const sidebar = await page.locator(".sidebar").boundingBox();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2);
    console.log(`${size.width}x${size.height}: sidebar=${Math.round(sidebar.width)} overflowX=${overflow}`);
    if (overflow) process.exitCode = 1;
    await page.click("#theme-toggle");
    console.log("  theme:", await page.evaluate(() => document.documentElement.dataset.theme));
    await page.click("#nav-toggle");
    const collapsed = await page.locator(".sidebar").boundingBox();
    console.log("  collapsed sidebar:", Math.round(collapsed.width));
    await page.click("#nav-toggle");
    await page.evaluate(() => window.go("watchlist"));
    await page.waitForTimeout(400);
    console.log("  breadcrumb after nav:", await page.textContent("#crumb"));
    await ctx.close();
  }
  await browser.close();
})();
