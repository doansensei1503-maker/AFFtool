const { chromium } = require('playwright');
const path = require('path'), fs = require('fs'), os = require('os');
const EXT = path.resolve(__dirname, '..', 'extension');
const OUT = path.join(__dirname, '..', 'docs', 'screenshots', 'after');
fs.mkdirSync(OUT, { recursive: true });
(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'afftool-ext-capture-'));
  const ctx = await chromium.launchPersistentContext(dir, {
    channel: 'msedge', headless: false,
    args: [`--disable-extensions-except=${EXT}`, `--load-extension=${EXT}`],
    viewport: { width: 1280, height: 800 },
  });
  let [sw] = ctx.serviceWorkers();
  if (!sw) sw = await ctx.waitForEvent('serviceworker', { timeout: 15000 });
  const extId = new URL(sw.url()).host;
  const page = await ctx.newPage();
  await page.goto(`chrome-extension://${extId}/sidepanel.html`);
  await page.waitForTimeout(1200);
  await page.screenshot({ path: path.join(OUT, 'extension-side-panel-1280x800.png') });
  await page.close();
  await ctx.close();
  console.log('Captured extension side panel');
})();
