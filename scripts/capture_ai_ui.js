// Screenshot the real desktop app UI (HTTP served on 127.0.0.1:5010 by desktop_app.py)
const { chromium } = require("@playwright/test");
(async () => {
  const b = await chromium.launch({ headless: true, channel: "msedge" });
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  await p.goto("http://127.0.0.1:5010/#settings");
  await p.waitForSelector("#cfg-model", { timeout: 20000 });
  await p.screenshot({ path: "docs/screenshots/directive018_ai_connection_center.png", fullPage: true });
  await p.goto("http://127.0.0.1:5010/#ai");
  await p.waitForSelector("#chat-input", { timeout: 20000 });
  await p.screenshot({ path: "docs/screenshots/directive018_ai_assistant.png", fullPage: true });
  await b.close();
})();
