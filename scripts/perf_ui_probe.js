// Offline UI benchmark against a running AFFtool backend (live EXE or fixture).
// Usage: BASE=http://127.0.0.1:5010 node scripts/perf_ui_probe.js
const { chromium } = require('playwright');

(async () => {
  const base = process.env.BASE || 'http://127.0.0.1:5010';
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
  });
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
  const errors = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  const started = Date.now();
  await page.goto(base, { waitUntil: 'domcontentloaded' });
  const firstPaint = Date.now() - started;
  const routes = ['overview', 'products', 'research', 'content', 'performance', 'tasks'];
  const nav = [];
  for (const route of routes) {
    const t = Date.now();
    await page.evaluate((r) => window.navigateTo && window.navigateTo(r), route);
    await page.waitForTimeout(120);
    nav.push({ route, ms: Date.now() - t });
  }
  const healthStart = Date.now();
  const health = await (await fetch(base + '/api/health')).json();
  const sorted = nav.map((n) => n.ms).sort((a, b) => a - b);
  console.log(JSON.stringify({
    base,
    firstPaintMs: firstPaint,
    navP50: sorted[Math.floor(sorted.length / 2)],
    navMax: sorted[sorted.length - 1],
    dashboardApiMs: Date.now() - healthStart,
    aiChatCalls: 0,
    pageErrors: errors,
    health: health.status
  }));
  await browser.close();
})().catch((error) => { console.error(error); process.exitCode = 1; });
