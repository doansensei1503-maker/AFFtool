// Phase 00.1 faithful reproduction: reload exactly once per view, no
// race-inducing double navigation. Report visible text, pending state and
// console/network errors.
const { chromium } = require("@playwright/test");
const BASE = process.env.BASE || "http://127.0.0.1:5000";

(async () => {
  const browser = await chromium.launch();
  const results = [];
  for (const v of (process.env.VIEWS || "").split(",").filter(Boolean)) {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
    page.on("console", (m) => { if (m.type() === "error") errors.push("console: " + m.text()); });
    page.on("requestfailed", (r) => errors.push(`failed: ${new URL(r.url()).pathname} ${r.failure()?.errorText}`));
    page.on("response", (r) => { if (r.status() >= 400) errors.push(`http ${r.status()}: ${new URL(r.url()).pathname}`); });
    await page.goto(`${BASE}/#${v}`, { waitUntil: "networkidle" });
    await page.waitForTimeout(700);
    const text = ((await page.textContent("#view")) || "").replace(/\s+/g, " ").trim();
    results.push({ v, len: text.length, loading: text.includes("Đang tải…"), text: text.slice(0, 160), errors: errors.slice(0, 4) });
    await page.close();
  }
  for (const r of results) {
    console.log(`[${r.v}] len=${r.len} loading=${r.loading} :: ${r.text}`);
    r.errors.forEach((e) => console.log("    " + e.slice(0, 200)));
  }
  await browser.close();
})();
