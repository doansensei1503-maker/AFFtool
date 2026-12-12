// Capture real UI screenshots for Gate C acceptance (no mockups).
const { chromium } = require("@playwright/test");
const fs = require("fs");
const path = require("path");
const BASE = process.env.BASE || "http://127.0.0.1:5000";
const OUT = path.resolve(__dirname, "../docs/screenshots");
(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  await page.goto(`${BASE}/#dashboard`, { waitUntil: "networkidle" });
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(OUT, "ui_light_1366x768.png"), fullPage: false });
  await page.click("#theme-toggle");
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT, "ui_dark_1366x768.png") });
  await page.click("#nav-toggle");
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT, "ui_collapsed_1366x768.png") });
  await browser.close();
  console.log("saved 3 screenshots");
})();
