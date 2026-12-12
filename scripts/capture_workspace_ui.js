const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto('http://127.0.0.1:5177/');
  await page.evaluate(() => window.go && window.go('ai'));
  await page.waitForSelector('#chat-input');
  await page.fill('#chat-input', 'hoa hồng của sản phẩm này');
  await page.click('text=Xem ngữ cảnh');
  await page.waitForTimeout(500);
  await page.screenshot({ path: 'docs/screenshots/nextgen_ai_workspace.png', fullPage: true });
  await browser.close();
})();
