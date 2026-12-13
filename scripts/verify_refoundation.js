const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
  const errors = [], aiCalls = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('request', r => { if (r.url().includes('/api/ai/chat')) aiCalls.push(r.url()); });
  await page.goto('http://127.0.0.1:5200/', { waitUntil: 'networkidle' });
  await page.waitForTimeout(800);
  const base = {
    title: await page.title(),
    nav: await page.locator('#nav button').allTextContents(),
    route: await page.evaluate(() => window.routeState && window.routeState()),
    h1: await page.locator('#view h2').first().textContent().catch(() => null),
  };
  const routes = {};
  for (const v of ['research', 'catalog', 'content', 'performance', 'ai']) {
    await page.evaluate((x) => window.go(x, true), v);
    await page.waitForTimeout(900);
    routes[v] = await page.evaluate(() => ({
      ...window.routeState(),
      heading: document.querySelector('#view h2')?.textContent || '',
      contextChips: document.querySelectorAll('#chat-context-chips .chat-ctx').length,
    }));
  }
  await page.evaluate(() => window.go('overview', true));
  await page.waitForTimeout(500);
  await page.click('#ai-companion-open');
  await page.waitForTimeout(400);
  const companion = {
    visible: await page.locator('#ai-companion').isVisible(),
    context: await page.locator('#comp-context').textContent(),
  };
  await page.click('text=Mở toàn màn hình');
  await page.waitForTimeout(700);
  const elevated = await page.evaluate(() => ({ route: window.routeState().name, companionHidden: document.querySelector('#ai-companion')?.classList.contains('hidden') }));
  console.log(JSON.stringify({ base, routes, companion, elevated, aiCallsOnLoad: aiCalls.length, errors }, null, 2));
  await browser.close();
})();
