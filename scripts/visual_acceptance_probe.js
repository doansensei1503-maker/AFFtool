const { chromium } = require('playwright');

const base = process.env.BASE || 'http://127.0.0.1:5010';
const outDir = process.env.OUT_DIR || 'evidence/commercial-acceptance/responsive';
const fs = require('fs');
fs.mkdirSync(outDir, { recursive: true });

(async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  });
  const results = [];
  for (const [w, h] of [[360, 780], [768, 900], [1366, 768], [1920, 1080]]) {
    const page = await browser.newPage({ viewport: { width: w, height: h } });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    await page.goto(base, { waitUntil: 'domcontentloaded' });
    for (const route of ['overview', 'research', 'catalog', 'content', 'performance', 'tasks', 'settings', 'ai']) {
      await page.evaluate(r => window.go && window.go(r, true), route);
      await page.waitForTimeout(80);
      const state = await page.evaluate(() => window.routeState && window.routeState());
      const geometry = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
        visibleCards: document.querySelectorAll('main .card').length,
        navVisible: !!document.querySelector('#nav'),
        sidebarWidth: Math.round(document.querySelector('.sidebar').getBoundingClientRect().width),
      }));
      results.push({ viewport: `${w}x${h}`, route, state, ...geometry, errors: errors.length });
      if (route === 'overview' || route === 'catalog') {
        await page.screenshot({ path: `${outDir}/${w}-${route}.png`, fullPage: false });
      }
    }
    await page.close();
  }
  fs.writeFileSync(`${outDir}/assertions.json`, JSON.stringify(results, null, 2));
  const problems = results.filter(r => r.state?.state !== 'READY' || r.scrollWidth > r.clientWidth + 2 || r.errors);
  console.log(JSON.stringify({ total: results.length, problems: problems.length, samples: problems.slice(0, 8) }, null, 2));
  await browser.close();
  process.exitCode = problems.length ? 1 : 0;
})().catch(e => { console.error('VISUAL_PROBE_FAILED', e.message); process.exit(1); });
