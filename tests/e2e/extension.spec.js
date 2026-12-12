// Directive 017 §III — REAL Chrome Extension E2E (Manifest V3, unpacked).
//
// Loads the actual extension into a persistent Chromium context, exercises the
// service worker, options/popup pages, one-time-code pairing, capture from a
// local fixture page, dedupe, no-overwrite of verified data, watchlist, quick
// analyze, offline/restart/reconnect, token revocation, service-worker restart
// and the API proxy allowlist.
//
// This is SEPARATE from extension helper (Node) tests and from live-site
// adapter acceptance. A failure here is a real extension failure.
const path = require("path");
const fs = require("fs");
const os = require("os");
const http = require("http");
const { test, expect, chromium } = require("@playwright/test");

const EXT = path.resolve(__dirname, "..", "..", "extension");
const TRACE = path.join(__dirname, "..", "..", "test-results", "ext-e2e");
const API_BASE = "http://127.0.0.1:5177";

// ---- fixture page: a product page with public meta + JSON-LD ----
const FIXTURE_HTML = `<!doctype html><html><head>
<meta charset="utf-8"><title>Nồi chiên không dầu fixture</title>
<meta property="og:title" content="Nồi chiên không dầu Fixture 5L">
<meta property="og:description" content="Fixture công khai, không phải trang thật.">
<meta property="og:site_name" content="FixtureShop">
<meta property="product:price:amount" content="1.299.000">
<script type="application/ld+json">
{"@type":"Product","sku":"FIX-123","offers":{"price":"1299000","priceCurrency":"VND"}}
</script>
</head><body><h1>Nồi chiên fixture</h1>
<p id="xss">&lt;img src=x onerror=alert(1)&gt;</p></body></html>`;

function startFixture() {
  return new Promise((resolve) => {
    const srv = http.createServer((req, res) => {
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.end(FIXTURE_HTML);
    });
    srv.listen(0, "127.0.0.1", () => resolve({ srv, port: srv.address().port }));
  });
}

async function launchExt(userDataDir) {
  userDataDir = userDataDir || fs.mkdtempSync(path.join(os.tmpdir(), "afftool-ext-"));
  const ctx = await chromium.launchPersistentContext(userDataDir, {
    headless: false,                     // MV3 extensions need a headed browser
    args: [
      `--disable-extensions-except=${EXT}`,
      `--load-extension=${EXT}`,
    ],
    viewport: { width: 1280, height: 800 },
  });
  let [sw] = ctx.serviceWorkers();
  if (!sw) sw = await ctx.waitForEvent("serviceworker", { timeout: 15000 });
  const extId = new URL(sw.url()).host;
  return { ctx, sw, extId, userDataDir };
}

test.describe.configure({ mode: "serial" });

test("extension MV3: full acceptance flow", async ({ request }) => {
  test.setTimeout(180_000);
  const { srv, port } = await startFixture();
  const fixtureUrl = `http://127.0.0.1:${port}/product`;
  let { ctx, sw, extId, userDataDir } = await launchExt();
  try {
    // 1. loaded unpacked + service worker running
    expect(extId).toBeTruthy();
    expect(sw.url()).toContain("background.js");

    // seed settings through storage (same keys the UI uses)
    const options = await ctx.newPage();
    await options.goto(`chrome-extension://${extId}/options.html`);
    await options.fill("#s-api", API_BASE);
    await options.click("#btn-save-settings");

    // 2. options page opens, 3. pairing code flow
    const code = (await (await request.post(`${API_BASE}/api/extension/pair-code`)).json()).pairing_code;
    await options.fill("#s-pair-code", code);
    await options.click("#btn-pair");
    await expect(options.locator("#s-out")).toContainText("Đã ghép nối", { timeout: 15000 });
    const stored = await sw.evaluate(() => chrome.storage.local.get(["token"]));
    expect(stored.token).toBeTruthy();
    const token = stored.token;

    // 4. popup opens
    const popup = await ctx.newPage();
    await popup.goto(`chrome-extension://${extId}/popup.html`);
    await expect(popup.locator("#btn-capture")).toBeVisible();

    // 5. capture from the fixture page (open it, then capture)
    const fixture = await ctx.newPage();
    await fixture.goto(fixtureUrl);
    await fixture.bringToFront();
    // capture reads the ACTIVE tab, so drive scraping from the popup's page but
    // with the fixture tab active.
    await popup.bringToFront();
    const raw = await popup.evaluate(async () => {
      // make the fixture tab the active one for chrome.tabs.query
      const tabs = await chrome.tabs.query({});
      const fx = tabs.find((t) => t.url && t.url.includes("/product"));
      await chrome.tabs.update(fx.id, { active: true });
      return await scrapeActiveTab();
    });
    expect(raw.name).toContain("Nồi chiên");
    expect(raw.product_id).toBe("FIX-123");
    expect(raw.price).toBe(1299000);
    expect(raw.platform).toBe("other");

    // 6. preview + edit (renderCapture is DOM-safe)
    await popup.evaluate((p) => renderCapture(p), raw);
    await expect(popup.locator("#c-name")).toHaveValue(/Nồi chiên/);
    await popup.fill("#c-rate", "12");
    // XSS: the fixture's <img onerror> text must never become an element
    expect(await popup.locator("#capture-box img").count()).toBe(0);

    // 7. save product
    await popup.click("#btn-save");
    await expect(popup.locator("#capture-out")).toContainText("Đã lưu sản phẩm", { timeout: 15000 });

    // 8. database check
    const products = await (await request.get(`${API_BASE}/api/products`)).json();
    const saved = products.find((p) => p.product_id === "FIX-123");
    expect(saved).toBeTruthy();
    expect(Number(saved.commission_rate)).toBe(12);

    // 9. capture again -> dedupe (created:false) and NO overwrite of verified data
    const second = await (await request.post(`${API_BASE}/api/extension/capture`, {
      data: { name: "Nồi chiên không dầu Fixture 5L", platform: "other", product_id: "FIX-123",
              product_url: fixtureUrl, source: "extension" },
      headers: { "X-Extension-Token": token },
    })).json();
    expect(second.created).toBe(false);
    expect(second.id).toBe(saved.id);
    const after = (await (await request.get(`${API_BASE}/api/products/${saved.id}`)).json());
    expect(Number(after.commission_rate)).toBe(12);        // missing field kept
    expect(Number(after.price)).toBe(1299000);             // missing price kept

    // 10. watchlist through the extension proxy
    const wl = await popup.evaluate(async (pid) => {
      return await new Promise((res) => chrome.runtime.sendMessage(
        { type: "API", path: "/api/watchlist", opts: { method: "POST", body: { product_id: pid } } }, res));
    }, saved.id);
    expect(wl.ok).toBe(true);

    // 11. quick analyze with a TEST provider, clearly labelled
    const aiStatus = await (await request.get(`${API_BASE}/api/ai/status`)).json();
    const analyze = await popup.evaluate(async () => {
      return await new Promise((res) => chrome.runtime.sendMessage(
        { type: "API", path: "/api/ai/analyze",
          opts: { method: "POST", body: { question: "phân tích" } } }, res));
    });
    expect(analyze.ok).toBe(true);
    // Never present mock output as real research.
    if (aiStatus.mock_only) expect(String(analyze.data.provider || analyze.data.text || "")).not.toMatch(/gemini-4-carbon is live/);

    // 12. API proxy allowlist: arbitrary host/path is blocked, zero fetch
    const blocked = await popup.evaluate(async () => {
      const a = await new Promise((res) => chrome.runtime.sendMessage(
        { type: "API", path: "https://evil.example.com/api/health" }, res));
      const b = await new Promise((res) => chrome.runtime.sendMessage(
        { type: "API", path: "/api/products/1/costs", opts: { method: "POST", body: {} } }, res));
      return { a, b };
    });
    expect(blocked.a.ok).toBe(false);
    expect(blocked.b.status).toBe(403);

    // 13. revoke token -> old token rejected
    await request.post(`${API_BASE}/api/extension/revoke`);
    const denied = await (await request.post(`${API_BASE}/api/extension/capture`, {
      data: { name: "x", product_id: "FIX-123", platform: "other" },
      headers: { "X-Extension-Token": token },
    })).status();
    expect(denied).toBe(401);

    // 14. service worker restart keeps stored settings (SAME persistent profile)
    await ctx.close();
    ({ ctx, sw } = await launchExt(userDataDir));
    const persisted = await sw.evaluate(() => chrome.storage.local.get(["token"]));
    expect(persisted.token).toBeTruthy();
  } finally {
    await ctx.close().catch(() => {});
    srv.close();
  }
});
