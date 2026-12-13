// Capture REAL rendered AFFtool UI at the required desktop sizes.
// Usage: node scripts/capture_product_ui.js before|after [baseURL]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const label = process.argv[2] || 'before';
const base = process.argv[3] || 'http://127.0.0.1:5199';
const outDir = path.join(__dirname, '..', 'docs', 'screenshots', label);
fs.mkdirSync(outDir, { recursive: true });

const VIEWPORTS = [
  ['1280x720', 1280, 720, 1],
  ['1366x768', 1366, 768, 1],
  ['1920x1080', 1920, 1080, 1],
  ['1280x720@125', 1280, 720, 1.25],
  ['1366x768@150', 1366, 768, 1.5],
];

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  try {
    for (const [name, width, height, scale] of VIEWPORTS) {
      const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale });
      const page = await context.newPage();
      await page.goto(base + '/', { waitUntil: 'networkidle' });
      await page.waitForTimeout(700);
      await page.screenshot({ path: path.join(outDir, `overview-${name}.png`), fullPage: false });

      for (const theme of ['light', 'dark']) {
        await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
        await page.waitForTimeout(150);
        await page.screenshot({ path: path.join(outDir, `overview-${name}-${theme}.png`), fullPage: false });
      }

      if (name === '1366x768') {
        for (const view of ['research', 'products', 'content', 'performance', 'ai']) {
          const ok = await page.evaluate((v) => {
            if (!window.go) return false;
            window.go(v, true);
            return true;
          }, view);
          if (!ok) continue;
          await page.waitForTimeout(900);
          await page.screenshot({ path: path.join(outDir, `view-${view}-${name}.png`), fullPage: false });
        }
        // AI side panel from a business workspace.
        await page.evaluate(() => window.go && window.go('overview', true));
        await page.waitForTimeout(600);
        const sideBtn = page.locator('[data-ai-companion], #ai-companion-open').first();
        if (await sideBtn.count()) {
          await sideBtn.click();
          await page.waitForTimeout(600);
          await page.screenshot({ path: path.join(outDir, 'ai-side-panel-1366x768.png'), fullPage: false });
        }
      }
      await context.close();
    }
  } finally {
    await browser.close();
  }
  console.log(`Captured ${label} screenshots into ${outDir}`);
})();
